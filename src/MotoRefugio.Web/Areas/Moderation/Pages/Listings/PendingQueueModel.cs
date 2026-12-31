using System.Globalization;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Listings;
using AccountRow = MotoRefugio.Web.Data.Entities.Account;
using CityRow = MotoRefugio.Web.Data.Entities.City;
using ListingRow = MotoRefugio.Web.Data.Entities.Listing;

namespace MotoRefugio.Web.Areas.Moderation.Pages.Listings;

public sealed record PendingItem(
    long Id,
    string Pseudonym,
    string City,
    bool Sofa,
    bool Room,
    bool Tent,
    int MaxPeople,
    int MaxNights,
    bool BikeSpace,
    string HouseRules,
    string ReviewToken);

/// <summary>The pending queue, shared by the queue page and by the reject page when it re-renders with an error.</summary>
public abstract class PendingQueueModel(AppDbContext db) : PageModel
{
    public IReadOnlyList<PendingItem> Items { get; private set; } = [];

    /// <summary>The listing whose reject form had a blank reason.</summary>
    public long? ReasonErrorFor { get; protected set; }

    /// <summary>The reject form's reason was longer than the cap.</summary>
    public bool ReasonTooLong { get; protected set; }

    /// <summary>Resource key of the notice shown above the queue, from a whitelisted query flag.</summary>
    public string? NoticeKey { get; protected set; }

    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    protected string PendingUrl => $"/{Language}/mod/listings/pending/";

    protected string PendingUrlWithNotice(ModerationOutcome outcome) => outcome switch
    {
        ModerationOutcome.NotPending => PendingUrl + "?notice=already-decided",
        ModerationOutcome.Changed => PendingUrl + "?notice=changed",
        _ => PendingUrl,
    };

    protected async Task LoadAsync(CancellationToken ct)
    {
        Response.Headers.CacheControl = "no-store";
        var rows = await db.Set<ListingRow>().AsNoTracking().Where(l => l.Status == "pending")
            .Join(db.Set<AccountRow>().AsNoTracking(), l => l.HostId, a => a.Id, (l, a) => new { Listing = l, a.Pseudonym })
            .Join(db.Set<CityRow>().AsNoTracking(), x => x.Listing.CityId, c => c.Id, (x, c) => new { x.Listing, x.Pseudonym, City = c.Name })
            .OrderBy(x => x.Listing.Id)
            .Select(x => new
            {
                x.Listing.Id,
                x.Listing.CityId,
                x.Pseudonym,
                x.City,
                x.Listing.OffersSofa,
                x.Listing.OffersRoom,
                x.Listing.OffersTent,
                x.Listing.MaxPeople,
                x.Listing.MaxNights,
                x.Listing.BikeSpace,
                x.Listing.HouseRules,
            })
            .ToListAsync(ct);
        Items = rows.Select(x => new PendingItem(
                x.Id,
                x.Pseudonym,
                x.City,
                x.OffersSofa,
                x.OffersRoom,
                x.OffersTent,
                x.MaxPeople,
                x.MaxNights,
                x.BikeSpace,
                x.HouseRules,
                ListingModerationService.ReviewToken(x.CityId, x.HouseRules)))
            .ToList();
    }
}
