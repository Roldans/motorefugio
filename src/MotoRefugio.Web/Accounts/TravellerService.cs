using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Accounts;

public enum TravellerOutcome
{
    Saved,
    AlreadyTraveller,
    SwitchClosed,
    Invalid,
    NotFound,
}

public sealed record TravellerResult(TravellerOutcome Outcome, IReadOnlyList<string> Errors)
{
    public static TravellerResult Of(TravellerOutcome outcome) => new(outcome, []);
}

/// <summary>Adds the traveller role to an existing account (FR-005), refused while the registration switch is closed (FR-026).</summary>
public sealed class TravellerService(AppDbContext db)
{
    public async Task<TravellerResult> BecomeTravellerAsync(long accountId, string? bikeRaw, CancellationToken ct)
    {
        var state = await db.Set<Account>().AsNoTracking().Where(a => a.Id == accountId)
            .Select(a => new { a.IsTraveller }).FirstOrDefaultAsync(ct);
        if (state is null)
        {
            return TravellerResult.Of(TravellerOutcome.NotFound);
        }

        if (state.IsTraveller)
        {
            return TravellerResult.Of(TravellerOutcome.AlreadyTraveller);
        }

        var bike = AccountRules.ValidateBike(bikeRaw);
        if (!bike.IsOk)
        {
            return new TravellerResult(TravellerOutcome.Invalid, [AccountFields.Bike]);
        }

        if (await PromoteAsync(db, accountId, bike.Value!, ct) > 0)
        {
            return TravellerResult.Of(TravellerOutcome.Saved);
        }

        var now = await db.Set<Account>().AsNoTracking().Where(a => a.Id == accountId).Select(a => new { a.IsTraveller })
            .FirstOrDefaultAsync(ct);
        return TravellerResult.Of(now is null
            ? TravellerOutcome.NotFound
            : now.IsTraveller ? TravellerOutcome.AlreadyTraveller : TravellerOutcome.SwitchClosed);
    }

    /// <summary>
    /// One statement that checks the switch and makes the account a traveller, so a switch closed in between cannot be
    /// missed. Returns the rows changed: 0 when the switch is closed, the account is already a traveller or is gone.
    /// </summary>
    internal static Task<int> PromoteAsync(AppDbContext db, long accountId, string bike, CancellationToken ct)
        => db.Set<Account>()
            .Where(a => a.Id == accountId && !a.IsTraveller
                && db.Set<SiteSetting>().Any(s => s.Id == SiteSetting.SingleRowId && s.TravellerRegistrationOpen))
            .ExecuteUpdateAsync(u => u.SetProperty(a => a.IsTraveller, true).SetProperty(a => a.Bike, bike), ct);
}
