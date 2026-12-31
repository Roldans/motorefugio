using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Accounts;

public sealed record TravellerSwitchState(bool Open, int ApprovedHosts, int Target);

/// <summary>The moderator's switch for traveller sign-ups (FR-004, FR-026) and the count of approved hosts it is judged by.</summary>
public sealed class TravellerSwitchService(AppDbContext db, TimeProvider time)
{
    public const int HostTarget = 20;

    private const string DecisionLabel = "traveller-registration";

    public async Task<TravellerSwitchState> GetAsync(CancellationToken ct)
    {
        var open = await db.Set<SiteSetting>().AsNoTracking()
            .Where(s => s.Id == SiteSetting.SingleRowId).Select(s => s.TravellerRegistrationOpen).SingleAsync(ct);
        // Counts distinct hosts, which equals approved listings today (one listing per host) and stays correct if that changes.
        var approved = await db.Set<Listing>().AsNoTracking()
            .Where(l => l.Status == ListingStatuses.Approved).Select(l => l.HostId).Distinct().CountAsync(ct);
        return new TravellerSwitchState(open, approved, HostTarget);
    }

    /// <summary>Sets the switch; true when it changed. Setting the state it already has writes no decision.</summary>
    public async Task<bool> SetAsync(bool open, CancellationToken ct)
    {
        await using var transaction = await db.Database.BeginTransactionAsync(ct);
        var changed = await db.Set<SiteSetting>()
            .Where(s => s.Id == SiteSetting.SingleRowId && s.TravellerRegistrationOpen != open)
            .ExecuteUpdateAsync(u => u.SetProperty(s => s.TravellerRegistrationOpen, open), ct);
        if (changed == 0)
        {
            return false;
        }

        db.Add(new ModeratorDecision
        {
            Action = open ? ModeratorActions.SwitchOpen : ModeratorActions.SwitchClose,
            SubjectPublicId = null,
            TargetLabel = DecisionLabel,
            Reason = null,
            DecidedAt = time.GetUtcNow(),
        });
        await db.SaveChangesAsync(ct);
        await transaction.CommitAsync(ct);
        return true;
    }
}
