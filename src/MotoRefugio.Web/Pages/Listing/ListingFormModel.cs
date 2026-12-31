using System.Globalization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Listings;
using ListingRow = MotoRefugio.Web.Data.Entities.Listing;
using RegionRow = MotoRefugio.Web.Data.Entities.Region;

namespace MotoRefugio.Web.Pages.Listing;

public sealed record CityOption(long Id, string Name);

public sealed record RegionGroup(string Name, IReadOnlyList<CityOption> Cities);

/// <summary>The listing form fields shared by the new and the edit page. The host id is never a form field.</summary>
public abstract class ListingFormModel(AppDbContext db) : PageModel
{
    [BindProperty]
    public long CityId { get; set; }

    [BindProperty]
    public bool OffersSofa { get; set; }

    [BindProperty]
    public bool OffersRoom { get; set; }

    [BindProperty]
    public bool OffersTent { get; set; }

    [BindProperty]
    public int MaxPeople { get; set; }

    [BindProperty]
    public int MaxNights { get; set; }

    [BindProperty]
    public string? HouseRules { get; set; }

    [BindProperty]
    public bool BikeSpace { get; set; }

    public HashSet<string> Errors { get; } = new(StringComparer.Ordinal);

    public IReadOnlyList<RegionGroup> Regions { get; private set; } = [];

    public string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    protected ListingInput ToInput() => new(CityId, OffersSofa, OffersRoom, OffersTent, MaxPeople, MaxNights, HouseRules, BikeSpace);

    protected void Fill(ListingRow listing)
    {
        CityId = listing.CityId;
        OffersSofa = listing.OffersSofa;
        OffersRoom = listing.OffersRoom;
        OffersTent = listing.OffersTent;
        MaxPeople = listing.MaxPeople;
        MaxNights = listing.MaxNights;
        HouseRules = listing.HouseRules;
        BikeSpace = listing.BikeSpace;
    }

    protected async Task LoadRegionsAsync(CancellationToken ct)
    {
        var language = Language;
        var rows = await db.Set<RegionRow>().AsNoTracking().Where(r => r.IsOpen)
            .Join(
                db.Set<Data.Entities.City>().AsNoTracking(),
                r => r.Id,
                c => c.RegionId,
                (r, c) => new { r.Id, r.NameEs, r.NameIt, r.NameEn, CityId = c.Id, CityName = c.Name })
            .ToListAsync(ct);
        Regions =
        [
            .. rows.GroupBy(x => new { x.Id, Name = language switch { "it" => x.NameIt, "en" => x.NameEn, _ => x.NameEs } })
                .OrderBy(g => g.Key.Name, StringComparer.CurrentCultureIgnoreCase)
                .Select(g => new RegionGroup(
                    g.Key.Name,
                    [.. g.OrderBy(x => x.CityName, StringComparer.CurrentCultureIgnoreCase).Select(x => new CityOption(x.CityId, x.CityName))])),
        ];
    }

    protected string AccountUrl => $"/{Language}/account/";

    protected void AddErrors(IEnumerable<string> fields)
    {
        Errors.UnionWith(fields);
        ModelState.Clear();
    }
}
