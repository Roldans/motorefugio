using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using AccountRow = MotoRefugio.Web.Data.Entities.Account;
using CityRow = MotoRefugio.Web.Data.Entities.City;
using ListingRow = MotoRefugio.Web.Data.Entities.Listing;
using RegionRow = MotoRefugio.Web.Data.Entities.Region;

namespace MotoRefugio.Web.Pages.Browse;

public sealed class CityModel(AppDbContext db) : PageModel
{
    public string Language => BrowseText.Language;

    public string CityName { get; private set; } = string.Empty;

    public string RegionName { get; private set; } = string.Empty;

    public IReadOnlyList<CityCard> Cards { get; private set; } = [];

    public async Task<IActionResult> OnGetAsync(long cityId, CancellationToken ct)
    {
        var city = await db.Set<CityRow>().AsNoTracking()
            .Where(c => c.Id == cityId)
            .Join(db.Set<RegionRow>().AsNoTracking(), c => c.RegionId, r => r.Id, (c, r) => new { c.Name, r.NameEs, r.NameIt, r.NameEn })
            .FirstOrDefaultAsync(ct);
        if (city is null)
        {
            return NotFound();
        }

        var cards = await db.Set<ListingRow>().AsNoTracking()
            .Where(l => l.CityId == cityId && l.Status == ListingStatuses.Approved)
            .OrderBy(l => l.Id)
            .Join(
                db.Set<AccountRow>().AsNoTracking(),
                l => l.HostId,
                a => a.Id,
                (l, a) => new CityCard(l.Id, a.Pseudonym, l.OffersSofa, l.OffersRoom, l.OffersTent, l.MaxPeople))
            .ToListAsync(ct);
        if (cards.Count == 0)
        {
            return NotFound();
        }

        CityName = city.Name;
        RegionName = BrowseText.RegionName(city.NameEs, city.NameIt, city.NameEn);
        Cards = cards;
        return Page();
    }
}
