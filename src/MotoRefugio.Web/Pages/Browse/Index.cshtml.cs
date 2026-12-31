using System.Globalization;
using System.Text.Json;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using CityRow = MotoRefugio.Web.Data.Entities.City;
using ListingRow = MotoRefugio.Web.Data.Entities.Listing;
using RegionRow = MotoRefugio.Web.Data.Entities.Region;

namespace MotoRefugio.Web.Pages.Browse;

public sealed class IndexModel(AppDbContext db) : PageModel
{
    public string Language => BrowseText.Language;

    public IReadOnlyList<BrowseCountry> Countries { get; private set; } = [];

    /// <summary>City-centre pins for the optional map: approved cities only, with nothing beyond what the list already shows.</summary>
    public string PinsJson { get; private set; } = "[]";

    public async Task OnGetAsync(CancellationToken ct)
    {
        var rows = await db.Set<ListingRow>().AsNoTracking()
            .Where(l => l.Status == ListingStatuses.Approved)
            .Join(db.Set<CityRow>().AsNoTracking(), l => l.CityId, c => c.Id, (l, c) => new { c.Id, c.Name, c.Lat, c.Lon, c.RegionId })
            .Join(
                db.Set<RegionRow>().AsNoTracking(),
                x => x.RegionId,
                r => r.Id,
                (x, r) => new { CityId = x.Id, CityName = x.Name, x.Lat, x.Lon, RegionId = r.Id, r.Country, r.NameEs, r.NameIt, r.NameEn })
            .GroupBy(x => new { x.CityId, x.CityName, x.Lat, x.Lon, x.RegionId, x.Country, x.NameEs, x.NameIt, x.NameEn })
            .Select(g => new { g.Key.CityId, g.Key.CityName, g.Key.Lat, g.Key.Lon, g.Key.RegionId, g.Key.Country, g.Key.NameEs, g.Key.NameIt, g.Key.NameEn, Count = g.Count() })
            .ToListAsync(ct);

        Countries =
        [
            .. rows.GroupBy(x => x.Country)
                .OrderBy(g => g.Key, StringComparer.Ordinal)
                .Select(country => new BrowseCountry(
                    country.Key,
                    [
                        .. country.GroupBy(x => new { x.RegionId, Name = BrowseText.RegionName(x.NameEs, x.NameIt, x.NameEn) })
                            .OrderBy(g => g.Key.Name, StringComparer.CurrentCultureIgnoreCase)
                            .Select(region => new BrowseRegion(
                                region.Key.Name,
                                region.Sum(x => x.Count),
                                [
                                    .. region.OrderBy(x => x.CityName, StringComparer.CurrentCultureIgnoreCase)
                                        .Select(x => new BrowseCity(x.CityId, x.CityName, x.Lat, x.Lon, x.Count)),
                                ])),
                    ])),
        ];

        PinsJson = BuildPinsJson(Countries.SelectMany(c => c.Regions).SelectMany(r => r.Cities), Language);
    }

    private static string BuildPinsJson(IEnumerable<BrowseCity> cities, string language)
        => JsonSerializer.Serialize(cities.Select(city => new
        {
            id = city.Id,
            name = city.Name,
            lat = city.Lat,
            lon = city.Lon,
            count = city.Count,
            href = string.Create(CultureInfo.InvariantCulture, $"/{language}/cities/{city.Id}/"),
        }));
}
