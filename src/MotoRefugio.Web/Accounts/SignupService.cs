using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;
using MotoRefugio.Web.Web;
using Npgsql;

namespace MotoRefugio.Web.Accounts;

public sealed record SignupRequest(
    string Email,
    string? Pseudonym,
    IReadOnlyCollection<string>? Languages,
    string? InterfaceLanguage,
    bool Over18,
    bool AcceptPrivacy,
    bool AcceptTerms,
    bool Traveller = false,
    string? Bike = null);

public enum AccountOutcome
{
    Saved,
    Invalid,
    PseudonymTaken,
    EmailTaken,
    TravellerClosed,
    NotFound,
    Unavailable,
}

public sealed record AccountResult(AccountOutcome Outcome, Account? Account, IReadOnlyList<string> Errors)
{
    public bool Succeeded => Outcome == AccountOutcome.Saved;

    public static AccountResult Invalid(params string[] fields) => new(AccountOutcome.Invalid, null, fields);

    public static AccountResult Failed(AccountOutcome outcome) => new(outcome, null, []);
}

public static class AccountFields
{
    public const string Pseudonym = "Pseudonym";
    public const string Languages = "Languages";
    public const string InterfaceLanguage = "InterfaceLanguage";
    public const string Bike = "Bike";
    public const string Over18 = "Over18";
    public const string AcceptPrivacy = "AcceptPrivacy";
    public const string AcceptTerms = "AcceptTerms";
}

public sealed class SignupService(AppDbContext db, TimeProvider time)
{
    private const string PseudonymIndex = "ux_account_pseudonym_lower";
    private const string EmailIndex = "ux_account_email_lower";

    public async Task<AccountResult> CompleteAsync(SignupRequest request, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(request);
        var invalid = new List<string>();
        var (pseudonym, languages) = ValidateProfile(request.Pseudonym, request.Languages, request.InterfaceLanguage, invalid);
        if (!request.Over18)
        {
            invalid.Add(AccountFields.Over18);
        }

        if (!request.AcceptPrivacy)
        {
            invalid.Add(AccountFields.AcceptPrivacy);
        }

        if (!request.AcceptTerms)
        {
            invalid.Add(AccountFields.AcceptTerms);
        }

        var bike = default(BikeResult);
        if (request.Traveller)
        {
            bike = AccountRules.ValidateBike(request.Bike);
            if (!bike.IsOk)
            {
                invalid.Add(AccountFields.Bike);
            }
        }

        var email = request.Email?.Trim().ToLowerInvariant();
        if (string.IsNullOrEmpty(email))
        {
            return AccountResult.Failed(AccountOutcome.EmailTaken);
        }

        if (invalid.Count > 0)
        {
            return AccountResult.Invalid([.. invalid]);
        }

        // Best-effort pre-checks; the unique indexes on lower(email) and lower(pseudonym) with the 23505 mapping are authoritative.
        if (await db.Set<Account>().AnyAsync(a => a.Email.ToLower() == email, ct))
        {
            return AccountResult.Failed(AccountOutcome.EmailTaken);
        }

        var lowered = pseudonym!.ToLowerInvariant();
        if (await db.Set<Account>().AnyAsync(a => a.Pseudonym.ToLower() == lowered, ct))
        {
            return AccountResult.Failed(AccountOutcome.PseudonymTaken);
        }

        var privacy = await CurrentVersionAsync("privacy_notice", ct);
        var terms = await CurrentVersionAsync("terms", ct);
        if (privacy is not { } privacyId || terms is not { } termsId)
        {
            return AccountResult.Failed(AccountOutcome.Unavailable);
        }

        var now = time.GetUtcNow();
        var account = new Account
        {
            Email = email,
            Pseudonym = pseudonym,
            Languages = languages!,
            InterfaceLanguage = request.InterfaceLanguage!,
            LastActivityOn = time.TodayInMadrid(),
        };
        return await SaveAsync(account, privacyId, termsId, now, request.Traveller ? bike.Value : null, ct);
    }

    public async Task<AccountResult> UpdateProfileAsync(
        long accountId, string? pseudonymRaw, IReadOnlyCollection<string>? languageCodes, string? interfaceLanguage,
        string? bikeRaw, CancellationToken ct)
    {
        var invalid = new List<string>();
        var (pseudonym, languages) = ValidateProfile(pseudonymRaw, languageCodes, interfaceLanguage, invalid);
        var account = await db.Set<Account>().FirstOrDefaultAsync(a => a.Id == accountId, ct);
        if (account is null)
        {
            return invalid.Count > 0 ? AccountResult.Invalid([.. invalid]) : AccountResult.Failed(AccountOutcome.NotFound);
        }

        // The bike belongs to travellers only (FR-007); a host-only account never stores one, whatever is posted.
        var bike = account.IsTraveller ? AccountRules.ValidateBike(bikeRaw) : default;
        if (account.IsTraveller && !bike.IsOk)
        {
            invalid.Add(AccountFields.Bike);
        }

        if (invalid.Count > 0)
        {
            return AccountResult.Invalid([.. invalid]);
        }

        var lowered = pseudonym!.ToLowerInvariant();
        // Best-effort pre-check; the unique index on lower(pseudonym) with the 23505 mapping is authoritative.
        if (await db.Set<Account>().AnyAsync(a => a.Id != accountId && a.Pseudonym.ToLower() == lowered, ct))
        {
            return AccountResult.Failed(AccountOutcome.PseudonymTaken);
        }

        account.Pseudonym = pseudonym;
        account.Languages = languages!;
        account.InterfaceLanguage = interfaceLanguage!;
        if (account.IsTraveller)
        {
            account.Bike = bike.Value;
        }

        try
        {
            await db.SaveChangesAsync(ct);
        }
        catch (DbUpdateException ex) when (UniqueViolation(ex) is { } outcome)
        {
            return AccountResult.Failed(outcome);
        }

        return new AccountResult(AccountOutcome.Saved, account, []);
    }

    private static (string? Pseudonym, string[]? Languages) ValidateProfile(
        string? pseudonymRaw, IReadOnlyCollection<string>? languageCodes, string? interfaceLanguage, List<string> invalid)
    {
        var pseudonym = AccountRules.ValidatePseudonym(pseudonymRaw);
        if (!pseudonym.IsOk)
        {
            invalid.Add(AccountFields.Pseudonym);
        }

        var languages = AccountRules.NormaliseLanguages(languageCodes);
        if (languages is null)
        {
            invalid.Add(AccountFields.Languages);
        }

        if (!SupportedLanguages.IsSupported(interfaceLanguage))
        {
            invalid.Add(AccountFields.InterfaceLanguage);
        }

        return (pseudonym.Value, languages);
    }

    private async Task<AccountResult> SaveAsync(
        Account account, long privacy, long terms, DateTimeOffset now, string? travellerBike, CancellationToken ct)
    {
        await using var transaction = await db.Database.BeginTransactionAsync(ct);
        try
        {
            db.Add(account);
            await db.SaveChangesAsync(ct);
            db.AddRange(
                Consent(account.Id, "age_18_plus", null, now),
                Consent(account.Id, "privacy_notice", privacy, now),
                Consent(account.Id, "terms", terms, now));
            await db.SaveChangesAsync(ct);
            if (travellerBike is not null)
            {
                // The switch is checked in the same statement that sets the role, inside this transaction (FR-026).
                if (await TravellerService.PromoteAsync(db, account.Id, travellerBike, ct) == 0)
                {
                    await transaction.RollbackAsync(ct);
                    db.ChangeTracker.Clear();
                    return AccountResult.Failed(AccountOutcome.TravellerClosed);
                }

                account.IsTraveller = true;
                account.Bike = travellerBike;
                db.Entry(account).State = EntityState.Unchanged;
            }

            await transaction.CommitAsync(ct);
        }
        catch (DbUpdateException ex) when (UniqueViolation(ex) is { } outcome)
        {
            db.ChangeTracker.Clear();
            return AccountResult.Failed(outcome);
        }

        return new AccountResult(AccountOutcome.Saved, account, []);
    }

    private static ConsentRecord Consent(long accountId, string kind, long? versionId, DateTimeOffset at)
        => new() { AccountId = accountId, Kind = kind, LegalTextVersionId = versionId, AcceptedAt = at };

    private async Task<long?> CurrentVersionAsync(string document, CancellationToken ct)
        => await db.Set<LegalTextVersion>().AsNoTracking().Where(v => v.Document == document)
            .OrderByDescending(v => v.PublishedOn).ThenByDescending(v => v.Id)
            .Select(v => (long?)v.Id).FirstOrDefaultAsync(ct);

    private static AccountOutcome? UniqueViolation(DbUpdateException ex)
    {
        if (ex.InnerException is not PostgresException { SqlState: PostgresErrorCodes.UniqueViolation } pg)
        {
            return null;
        }

        return pg.ConstraintName switch
        {
            PseudonymIndex => AccountOutcome.PseudonymTaken,
            EmailIndex => AccountOutcome.EmailTaken,
            _ => null,
        };
    }
}
