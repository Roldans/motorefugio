using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;
using Npgsql;

namespace MotoRefugio.Web.Listings;

public enum ListingOutcome
{
    Saved,
    Invalid,
    AlreadyHasListing,
    NotFound,
    NotAllowed,
    Unavailable,
}

public sealed record ListingResult(
    ListingOutcome Outcome, Listing? Listing, IReadOnlyList<string> Errors, bool SentBackToPending = false)
{
    public bool Succeeded => Outcome == ListingOutcome.Saved;

    public static ListingResult Failed(ListingOutcome outcome) => new(outcome, null, []);

    public static ListingResult Invalid(IReadOnlyList<string> fields) => new(ListingOutcome.Invalid, null, fields);
}

/// <summary>
/// The host's own listing: create, edit, pause, resume, delete. The host id always comes from the session, never from a
/// form, so a host can only touch their own listing.
/// </summary>
public sealed class ListingService(AppDbContext db, TimeProvider time, ListingEmails emails)
{
    private const string HostIndex = "ix_listing_host_id";
    private const string PublicationConsent = "listing_publication";

    public async Task<ListingResult> CreateAsync(long hostId, ListingInput input, bool consentGiven, CancellationToken ct)
    {
        var validation = ListingRules.Validate(input);
        var invalid = new List<string>(validation.Invalid);
        if (!consentGiven)
        {
            invalid.Add(ListingFields.Consent);
        }

        if (!invalid.Contains(ListingFields.City) && !await CityIsInOpenRegionAsync(input.CityId, ct))
        {
            invalid.Add(ListingFields.City);
        }

        if (invalid.Count > 0)
        {
            return ListingResult.Invalid(invalid);
        }

        if (!await db.Set<Account>().AnyAsync(a => a.Id == hostId, ct))
        {
            return ListingResult.Failed(ListingOutcome.NotFound);
        }

        // Best-effort pre-check; the unique index on host_id with the 23505 mapping is authoritative.
        if (await db.Set<Listing>().AnyAsync(l => l.HostId == hostId, ct))
        {
            return ListingResult.Failed(ListingOutcome.AlreadyHasListing);
        }

        var version = await CurrentPrivacyVersionAsync(ct);
        if (version is not { } versionId)
        {
            return ListingResult.Failed(ListingOutcome.Unavailable);
        }

        var listing = Apply(new Listing { HostId = hostId, Status = ListingStatuses.Pending }, input, validation.HouseRules);
        await using var transaction = await db.Database.BeginTransactionAsync(ct);
        try
        {
            db.Add(listing);
            await db.SaveChangesAsync(ct);
            db.Add(new ConsentRecord
            {
                AccountId = hostId,
                Kind = PublicationConsent,
                LegalTextVersionId = versionId,
                AcceptedAt = time.GetUtcNow(),
            });
            await db.SaveChangesAsync(ct);
            await transaction.CommitAsync(ct);
        }
        catch (DbUpdateException ex) when (IsHostIndexViolation(ex))
        {
            db.ChangeTracker.Clear();
            return ListingResult.Failed(ListingOutcome.AlreadyHasListing);
        }

        await emails.SendPendingToModeratorsAsync(ct);
        return new ListingResult(ListingOutcome.Saved, listing, []);
    }

    public async Task<ListingResult> UpdateAsync(long hostId, ListingInput input, CancellationToken ct)
    {
        var validation = ListingRules.Validate(input);
        var invalid = new List<string>(validation.Invalid);
        var listing = await db.Set<Listing>().FirstOrDefaultAsync(l => l.HostId == hostId, ct);
        if (listing is null)
        {
            return ListingResult.Failed(ListingOutcome.NotFound);
        }

        var cityChanged = listing.CityId != input.CityId;
        if (cityChanged && !invalid.Contains(ListingFields.City) && !await CityIsInOpenRegionAsync(input.CityId, ct))
        {
            invalid.Add(ListingFields.City);
        }

        if (invalid.Count > 0)
        {
            return ListingResult.Invalid(invalid);
        }

        var reviewedChanged = cityChanged || !string.Equals(listing.HouseRules, validation.HouseRules, StringComparison.Ordinal);
        var sentBack = SendBackToPending(listing, reviewedChanged);
        Apply(listing, input, validation.HouseRules);
        await db.SaveChangesAsync(ct);
        if (sentBack)
        {
            await emails.SendPendingToModeratorsAsync(ct);
        }

        return new ListingResult(ListingOutcome.Saved, listing, [], sentBack);
    }

    public Task<ListingResult> PauseAsync(long hostId, CancellationToken ct) => ChangeStatusAsync(hostId, ListingAction.Pause, ct);

    public Task<ListingResult> ResumeAsync(long hostId, CancellationToken ct) => ChangeStatusAsync(hostId, ListingAction.Resume, ct);

    // T072 and T078 extend this: declining the pending requests of the listing and freeing the slots (FR-056).
    public async Task<bool> DeleteAsync(long hostId, CancellationToken ct)
        => await db.Set<Listing>().Where(l => l.HostId == hostId).ExecuteDeleteAsync(ct) > 0;

    private async Task<ListingResult> ChangeStatusAsync(long hostId, ListingAction action, CancellationToken ct)
    {
        var listing = await db.Set<Listing>().FirstOrDefaultAsync(l => l.HostId == hostId, ct);
        if (listing is null)
        {
            return ListingResult.Failed(ListingOutcome.NotFound);
        }

        if (ListingStatusMap.Parse(listing.Status) is not { } status || !ListingStateMachine.CanApply(status, action))
        {
            return ListingResult.Failed(ListingOutcome.NotAllowed);
        }

        listing.Status = ListingStatusMap.ToText(ListingStateMachine.Apply(status, action)!.Value);
        await db.SaveChangesAsync(ct);
        return new ListingResult(ListingOutcome.Saved, listing, []);
    }

    // Approved or paused: a changed city or house rules goes back to review. Rejected: any resubmission does.
    // Pending stays pending and sends no second E02.
    private static bool SendBackToPending(Listing listing, bool reviewedChanged)
    {
        if (ListingStatusMap.Parse(listing.Status) is not { } status)
        {
            return false;
        }

        var action = status == ListingStatus.Rejected ? ListingAction.Resubmit : ListingAction.EditReviewedField;
        if ((status != ListingStatus.Rejected && !reviewedChanged) || !ListingStateMachine.CanApply(status, action))
        {
            return false;
        }

        listing.Status = ListingStatusMap.ToText(ListingStateMachine.Apply(status, action)!.Value);
        listing.RejectionReason = null;
        return true;
    }

    private static Listing Apply(Listing listing, ListingInput input, string houseRules)
    {
        listing.CityId = input.CityId;
        listing.OffersSofa = input.OffersSofa;
        listing.OffersRoom = input.OffersRoom;
        listing.OffersTent = input.OffersTent;
        listing.MaxPeople = (short)input.MaxPeople;
        listing.MaxNights = (short)input.MaxNights;
        listing.HouseRules = houseRules;
        listing.BikeSpace = input.BikeSpace;
        return listing;
    }

    private Task<bool> CityIsInOpenRegionAsync(long cityId, CancellationToken ct)
        => db.Set<City>().AsNoTracking()
            .Join(db.Set<Region>().AsNoTracking(), c => c.RegionId, r => r.Id, (c, r) => new { c.Id, r.IsOpen })
            .AnyAsync(x => x.Id == cityId && x.IsOpen, ct);

    private async Task<long?> CurrentPrivacyVersionAsync(CancellationToken ct)
        => await db.Set<LegalTextVersion>().AsNoTracking().Where(v => v.Document == "privacy_notice")
            .OrderByDescending(v => v.PublishedOn).ThenByDescending(v => v.Id)
            .Select(v => (long?)v.Id).FirstOrDefaultAsync(ct);

    private static bool IsHostIndexViolation(DbUpdateException ex)
        => ex.InnerException is PostgresException { SqlState: PostgresErrorCodes.UniqueViolation } pg
            && string.Equals(pg.ConstraintName, HostIndex, StringComparison.Ordinal);
}
