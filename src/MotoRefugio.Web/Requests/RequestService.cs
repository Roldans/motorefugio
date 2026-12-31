using System.Globalization;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Configurations;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;

namespace MotoRefugio.Web.Requests;

public enum RequestOutcome
{
    Sent,
    Invalid,
    PendingLimit,
    NotTraveller,
    Unavailable,
}

/// <param name="Request">The saved request when <see cref="RequestOutcome.Sent"/>.</param>
/// <param name="Invalid">The <see cref="RequestFields"/> names that failed.</param>
/// <param name="MaxNights">The most nights this listing accepts (listing limit capped at 7); 0 when the listing is unavailable.</param>
/// <param name="MaxPeople">The most people this listing accepts (listing limit capped at 5); 0 when the listing is unavailable.</param>
public sealed record RequestResult(
    RequestOutcome Outcome, ContactRequest? Request, IReadOnlyList<string> Invalid, int MaxNights, int MaxPeople)
{
    public bool Succeeded => Outcome == RequestOutcome.Sent;

    public static RequestResult Failed(RequestOutcome outcome, int maxNights = 0, int maxPeople = 0)
        => new(outcome, null, [], maxNights, maxPeople);
}

/// <summary>
/// A traveller's request to stay (FR-022 to FR-026, FR-031, FR-033). The traveller id always comes from the session. Every
/// refusal is decided here, on the server, whatever the form showed.
/// </summary>
public sealed class RequestService(AppDbContext db, TimeProvider time, AbuseLog abuse, RequestEmails emails, ILogger<RequestService> logger)
{
    public const int MaxPending = 3;

    public async Task<RequestResult> SendAsync(
        long travellerId, long listingId, RequestInput input, string? message, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(input);
        await using var transaction = await db.Database.BeginTransactionAsync(ct);
        // Two parallel sends by one traveller queue up here, so the pending count below is never read by both at once (C11).
        var locked = await db.Database
            .SqlQuery<long>($"SELECT id AS \"Value\" FROM account WHERE id = {travellerId} FOR UPDATE")
            .ToListAsync(ct);
        if (locked.Count == 0 || !await IsTravellerAsync(travellerId, ct))
        {
            return RequestResult.Failed(RequestOutcome.NotTraveller);
        }

        var listing = await db.Set<Listing>().AsNoTracking()
            .FirstOrDefaultAsync(l => l.Id == listingId && l.Status == ListingStatuses.Approved, ct);
        if (listing is null || listing.HostId == travellerId
            || await db.Set<Block>().AnyAsync(b => b.BlockerId == listing.HostId && b.BlockedId == travellerId, ct))
        {
            return RequestResult.Failed(RequestOutcome.Unavailable);
        }

        var maxNights = RequestRules.EffectiveMaxNights(listing.MaxNights);
        var maxPeople = RequestRules.EffectiveMaxPeople(listing.MaxPeople);
        var pending = await db.Set<ContactRequest>()
            .CountAsync(r => r.TravellerId == travellerId && r.State == ContactRequestStates.Pending, ct);
        if (pending >= MaxPending)
        {
            return RequestResult.Failed(RequestOutcome.PendingLimit, maxNights, maxPeople);
        }

        var validation = RequestRules.Validate(input, new RequestLimits(listing.MaxNights, listing.MaxPeople), time.TodayInMadrid());
        var invalid = new List<string>(validation.Invalid);
        var text = CleanMessage(message);
        if (text is null)
        {
            invalid.Add(RequestFields.Message);
        }

        if (invalid.Count > 0)
        {
            return new RequestResult(RequestOutcome.Invalid, null, invalid, maxNights, maxPeople);
        }

        var request = new ContactRequest
        {
            TravellerId = travellerId,
            HostId = listing.HostId,
            ListingId = listing.Id,
            ArrivalOn = input.ArrivalOn,
            DepartureOn = input.DepartureOn,
            People = (short)input.People,
            Message = text!,
            State = ContactRequestStates.Pending,
            SentAt = time.GetUtcNow(),
        };
        db.Add(request);
        await db.SaveChangesAsync(ct);
        await transaction.CommitAsync(ct);

        await AfterCommitAsync(request, ct);
        return new RequestResult(RequestOutcome.Sent, request, [], maxNights, maxPeople);
    }

    private async Task AfterCommitAsync(ContactRequest request, CancellationToken ct)
    {
        try
        {
            await abuse.RecordAsync(AbuseKinds.RequestSent, request.TravellerId.ToString(CultureInfo.InvariantCulture), ct);
        }
        catch (OperationCanceledException)
        {
            throw;
        }
#pragma warning disable CA1031 // The request is already saved; a failed log entry must not undo or hide it.
        catch (Exception ex)
#pragma warning restore CA1031
        {
            logger.LogError("Recording the request_sent log entry failed ({ExceptionType}).", ex.GetType().Name);
            foreach (var entry in db.ChangeTracker.Entries<AbuseLogEntry>().Where(e => e.State == EntityState.Added).ToList())
            {
                entry.State = EntityState.Detached;
            }
        }

        await emails.SendNewAsync(request, ct);
    }

    private Task<bool> IsTravellerAsync(long accountId, CancellationToken ct)
        => db.Set<Account>().AsNoTracking().AnyAsync(a => a.Id == accountId && a.IsTraveller, ct);

    // 1 to 500 characters after trimming; line breaks are kept, other control characters are refused.
    private static string? CleanMessage(string? raw)
    {
        var value = raw?.Trim();
        if (string.IsNullOrEmpty(value) || value.Length > ContactRequestConfiguration.MaxMessageLength)
        {
            return null;
        }

        return value.Any(c => (char.IsControl(c) && c is not '\n' and not '\r' and not '\t')
            || char.GetUnicodeCategory(c) == UnicodeCategory.Format) ? null : value;
    }
}
