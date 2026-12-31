using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using AccountRow = MotoRefugio.Web.Data.Entities.Account;
using CityRow = MotoRefugio.Web.Data.Entities.City;
using ListingRow = MotoRefugio.Web.Data.Entities.Listing;

namespace MotoRefugio.Web.Pages.Browse;

public sealed record PublicListing(
    long Id,
    long HostId,
    string Pseudonym,
    string CityName,
    long CityId,
    bool Sofa,
    bool Room,
    bool Tent,
    int MaxPeople,
    int MaxNights,
    bool BikeSpace,
    string HouseRules,
    string[] Languages);

public sealed class ListingModel(AppDbContext db) : PageModel
{
    public string Language => BrowseText.Language;

    public PublicListing? Item { get; private set; }

    public int Recommendations { get; private set; }

    public async Task<IActionResult> OnGetAsync(long listingId, CancellationToken ct)
    {
        Item = await db.Set<ListingRow>().AsNoTracking()
            .Where(l => l.Id == listingId && l.Status == ListingStatuses.Approved)
            .Join(db.Set<AccountRow>().AsNoTracking(), l => l.HostId, a => a.Id, (l, a) => new { l, a })
            .Join(
                db.Set<CityRow>().AsNoTracking(),
                x => x.l.CityId,
                c => c.Id,
                (x, c) => new PublicListing(
                    x.l.Id,
                    x.a.Id,
                    x.a.Pseudonym,
                    c.Name,
                    c.Id,
                    x.l.OffersSofa,
                    x.l.OffersRoom,
                    x.l.OffersTent,
                    x.l.MaxPeople,
                    x.l.MaxNights,
                    x.l.BikeSpace,
                    x.l.HouseRules,
                    x.a.Languages))
            .FirstOrDefaultAsync(ct);
        if (Item is null)
        {
            return NotFound();
        }

        Recommendations = RecommendationCounts.For(Item.HostId);
        return Page();
    }
}
