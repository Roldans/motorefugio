using System.Security.Cryptography;
using System.Text;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;

namespace MotoRefugio.Web.Listings;

public enum ModerationOutcome
{
    Done,
    NotFound,
    NotPending,
    ReasonRequired,
    ReasonTooLong,
    Changed,
}

/// <summary>
/// A moderator's decision on a pending listing. The status change and its ModeratorDecision row are one transaction;
/// the email to the host is sent only after the commit.
/// </summary>
public sealed class ListingModerationService(AppDbContext db, TimeProvider time, ListingEmails emails)
{
    public const int MaxReasonLength = 1000;

    /// <summary>
    /// A fingerprint of the fields a moderator reviews (city and house rules). The queue renders it and the decision posts
    /// it back, so a listing edited after the moderator loaded the queue cannot be decided unseen.
    /// </summary>
    public static string ReviewToken(long cityId, string houseRules)
        => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes($"{cityId}\n{houseRules}")));

    public Task<ModerationOutcome> ApproveAsync(long listingId, string? reviewToken, CancellationToken ct)
        => DecideAsync(listingId, ListingAction.Approve, null, reviewToken, ct);

    public Task<ModerationOutcome> RejectAsync(long listingId, string? reason, string? reviewToken, CancellationToken ct)
        => DecideAsync(listingId, ListingAction.Reject, reason?.Trim(), reviewToken, ct);

    private async Task<ModerationOutcome> DecideAsync(
        long listingId, ListingAction action, string? reason, string? reviewToken, CancellationToken ct)
    {
        if (action == ListingAction.Reject && string.IsNullOrWhiteSpace(reason))
        {
            return ModerationOutcome.ReasonRequired;
        }

        if (reason is { Length: > MaxReasonLength })
        {
            return ModerationOutcome.ReasonTooLong;
        }

        var listing = await db.Set<Listing>().AsNoTracking().FirstOrDefaultAsync(l => l.Id == listingId, ct);
        if (listing is null)
        {
            return ModerationOutcome.NotFound;
        }

        if (listing.Status != ListingStatuses.Pending)
        {
            return ModerationOutcome.NotPending;
        }

        if (!TokenMatches(reviewToken, listing.CityId, listing.HouseRules))
        {
            return ModerationOutcome.Changed;
        }

        var host = await db.Set<Account>().AsNoTracking().FirstOrDefaultAsync(a => a.Id == listing.HostId, ct);
        if (host is null)
        {
            return ModerationOutcome.NotFound;
        }

        var approved = action == ListingAction.Approve;
        var next = ListingStatusMap.ToText(approved ? ListingStatus.Approved : ListingStatus.Rejected);
        await using (var transaction = await db.Database.BeginTransactionAsync(ct))
        {
            // The status and reviewed-field filters make a second concurrent decision, or a decision on a listing edited
            // since it was reviewed, change nothing.
            var cityId = listing.CityId;
            var houseRules = listing.HouseRules;
            var changed = await db.Set<Listing>()
                .Where(l => l.Id == listingId && l.Status == ListingStatuses.Pending
                    && l.CityId == cityId && l.HouseRules == houseRules)
                .ExecuteUpdateAsync(
                    u => u.SetProperty(l => l.Status, next).SetProperty(l => l.RejectionReason, approved ? null : reason),
                    ct);
            if (changed == 0)
            {
                return ModerationOutcome.Changed;
            }

            db.Add(new ModeratorDecision
            {
                Action = approved ? ModeratorActions.Approve : ModeratorActions.Reject,
                SubjectPublicId = host.PublicId,
                TargetLabel = host.Pseudonym,
                Reason = approved ? null : reason,
                DecidedAt = time.GetUtcNow(),
            });
            await db.SaveChangesAsync(ct);
            await transaction.CommitAsync(ct);
        }

        if (approved)
        {
            await emails.SendApprovedAsync(host, ct);
        }
        else
        {
            await emails.SendRejectedAsync(host, reason!, ct);
        }

        return ModerationOutcome.Done;
    }

    private static bool TokenMatches(string? token, long cityId, string houseRules)
    {
        if (string.IsNullOrWhiteSpace(token))
        {
            return false;
        }

        return CryptographicOperations.FixedTimeEquals(
            Encoding.UTF8.GetBytes(token.Trim().ToUpperInvariant()),
            Encoding.UTF8.GetBytes(ReviewToken(cityId, houseRules)));
    }
}
