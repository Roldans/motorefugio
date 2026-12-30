using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;
using MotoRefugio.Web.Web;

namespace MotoRefugio.Web.Auth;

/// <summary>
/// Outcome of using a link. <see cref="Account"/> is set when someone is to be signed in;
/// <see cref="PendingEmail"/> is set for a new-signup link whose account does not exist yet.
/// A failed result carries only <see cref="TargetPath"/>, so the sign-in page can offer a fresh link.
/// </summary>
public sealed record ConsumeResult(
    bool Succeeded, Account? Account, string? PendingEmail, string? Kind, string? TargetPath)
{
    public static ConsumeResult Failed(string? targetPath) => new(false, null, null, null, targetPath);
}

public sealed class SignInLinkService(AppDbContext db, TimeProvider time, TargetRouteTable routes)
{
    public static readonly TimeSpan MagicLifetime = TimeSpan.FromMinutes(15);

    public static readonly TimeSpan EmailLinkLifetime = TimeSpan.FromDays(7);

    /// <summary>The absolute URL of a token, built from the configured public base URL (never the Host header).</summary>
    public static string BuildUrl(string publicBaseUrl, string token)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(publicBaseUrl);
        return $"{publicBaseUrl.TrimEnd('/')}/s/{token}";
    }

    /// <summary>Creates a magic link for an existing account. Returns the raw token, which is never stored.</summary>
    public Task<string> CreateMagicAsync(Account account, string? targetPath, string language, CancellationToken ct = default)
    {
        ArgumentNullException.ThrowIfNull(account);
        var target = TargetPaths.Resolve(targetPath, language, routes.Matches);
        return InsertAsync(SignInKinds.Magic, account.Id, null, target, MagicLifetime, ct);
    }

    /// <summary>Creates a magic link for an email that has no account yet; the target is the signup page.</summary>
    public Task<string> CreateMagicForNewEmailAsync(string normalisedEmail, string language, CancellationToken ct = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(normalisedEmail);
        return InsertAsync(SignInKinds.Magic, null, normalisedEmail, TargetPaths.Signup(language), MagicLifetime, ct);
    }

    /// <summary>Creates an email sign-in link valid for 7 days from now (call it when the email is sent).</summary>
    public Task<string> CreateEmailLinkAsync(Account account, string? targetPath, CancellationToken ct = default)
    {
        ArgumentNullException.ThrowIfNull(account);
        var target = TargetPaths.Resolve(targetPath, account.InterfaceLanguage, routes.Matches);
        return InsertAsync(SignInKinds.EmailLink, account.Id, null, target, EmailLinkLifetime, ct);
    }

    /// <summary>Marks the link used (atomically, once) and says who may be signed in. Malformed tokens never reach the database.</summary>
    public async Task<ConsumeResult> ConsumeAsync(string? token, CancellationToken ct = default)
    {
        if (!Tokens.IsWellFormed(token))
        {
            return ConsumeResult.Failed(null);
        }

        var hash = Tokens.Hash(token!);
        var now = time.GetUtcNow();
        var claimed = await db.Set<SignInLink>()
            .Where(l => l.TokenHash == hash && l.UsedAt == null && l.ExpiresAt > now)
            .ExecuteUpdateAsync(set => set.SetProperty(l => l.UsedAt, now), ct)
            .ConfigureAwait(false);

        var link = await db.Set<SignInLink>().AsNoTracking()
            .FirstOrDefaultAsync(l => l.TokenHash == hash, ct).ConfigureAwait(false);
        if (link is null || !Tokens.FixedTimeEquals(link.TokenHash, hash))
        {
            return ConsumeResult.Failed(null);
        }

        var language = TargetPaths.Language(link.TargetPath) ?? SupportedLanguages.Default;
        if (claimed != 1)
        {
            var next = link.PendingEmail is null ? TargetPaths.Resolve(link.TargetPath, language, routes.Matches) : null;
            return ConsumeResult.Failed(next);
        }

        if (link.AccountId is { } accountId)
        {
            var account = await db.Set<Account>().AsNoTracking().FirstOrDefaultAsync(a => a.Id == accountId, ct)
                .ConfigureAwait(false);
            return account is null
                ? ConsumeResult.Failed(null)
                : new ConsumeResult(true, account, null, link.Kind, TargetPaths.Resolve(link.TargetPath, language, routes.Matches));
        }

        var pending = link.PendingEmail!;
        var existing = await db.Set<Account>().AsNoTracking()
            .FirstOrDefaultAsync(a => a.Email.ToLower() == pending.ToLower(), ct).ConfigureAwait(false);
        return existing is not null
            ? new ConsumeResult(true, existing, null, SignInKinds.Magic, TargetPaths.Home(existing.InterfaceLanguage))
            : new ConsumeResult(true, null, pending, SignInKinds.Magic, TargetPaths.Signup(language));
    }

    private async Task<string> InsertAsync(
        string kind, long? accountId, string? pendingEmail, string target, TimeSpan lifetime, CancellationToken ct)
    {
        var token = Tokens.NewToken();
        db.Set<SignInLink>().Add(new SignInLink
        {
            Kind = kind,
            TokenHash = Tokens.Hash(token),
            AccountId = accountId,
            PendingEmail = pendingEmail,
            TargetPath = target,
            ExpiresAt = time.GetUtcNow().Add(lifetime),
        });
        await db.SaveChangesAsync(ct).ConfigureAwait(false);
        return token;
    }
}
