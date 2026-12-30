using System.Globalization;
using System.Security.Claims;
using Microsoft.AspNetCore.Authentication;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Auth;

public sealed class SessionService(AppDbContext db, TimeProvider time, DbTicketStore store)
{
    public static readonly TimeSpan Lifetime = TimeSpan.FromDays(30);

    /// <summary>Signs the account in. The moderator claim is added only for a magic-link sign-in (FR-048).</summary>
    public async Task SignInAsync(HttpContext context, Account account, string kind)
    {
        ArgumentNullException.ThrowIfNull(context);
        ArgumentNullException.ThrowIfNull(account);
        if (kind is not (SignInKinds.Magic or SignInKinds.EmailLink))
        {
            throw new ArgumentException("Unknown sign-in kind.", nameof(kind));
        }

        var claims = new List<Claim>
        {
            new(AuthClaims.Id, account.Id.ToString(CultureInfo.InvariantCulture)),
            new(AuthClaims.PublicId, account.PublicId.ToString()),
            new(AuthClaims.SignInKind, kind),
        };
        if (kind == SignInKinds.Magic && account.IsModerator)
        {
            claims.Add(new Claim(AuthClaims.Moderator, "true"));
        }

        var now = time.GetUtcNow();
        var properties = new AuthenticationProperties
        {
            IsPersistent = true,
            AllowRefresh = false,
            IssuedUtc = now,
            ExpiresUtc = now.Add(Lifetime),
        };
        var principal = new ClaimsPrincipal(new ClaimsIdentity(claims, AuthRegistration.Scheme));

        // FreshSignInMiddleware hid any incoming session cookie, so the handler stores a new key; the key the
        // browser held before is never reused and is deleted here once the sign-in has worked.
        await context.SignInAsync(AuthRegistration.Scheme, principal, properties).ConfigureAwait(false);
        if (context.Items.TryGetValue(FreshSignInMiddleware.StaleKeyItem, out var stale) && stale is string staleKey)
        {
            await store.RemoveAsync(staleKey).ConfigureAwait(false);
        }
    }

    public Task SignOutAsync(HttpContext context)
    {
        ArgumentNullException.ThrowIfNull(context);
        return context.SignOutAsync(AuthRegistration.Scheme);
    }

    /// <summary>Ends this session and deletes every other session of the account (FR-007).</summary>
    public async Task SignOutEverywhereAsync(HttpContext context, long accountId)
    {
        ArgumentNullException.ThrowIfNull(context);
        await context.SignOutAsync(AuthRegistration.Scheme).ConfigureAwait(false);
        await db.Set<Session>().Where(s => s.AccountId == accountId).ExecuteDeleteAsync(context.RequestAborted)
            .ConfigureAwait(false);
    }
}
