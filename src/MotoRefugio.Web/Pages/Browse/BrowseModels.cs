using System.Globalization;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Pages.Browse;

public sealed record BrowseCity(long Id, string Name, decimal Lat, decimal Lon, int Count);

public sealed record BrowseRegion(string Name, int Total, IReadOnlyList<BrowseCity> Cities);

public sealed record BrowseCountry(string Code, IReadOnlyList<BrowseRegion> Regions);

public sealed record CityCard(long Id, string Pseudonym, bool Sofa, bool Room, bool Tent, int MaxPeople);

public static class BrowseText
{
    public static string Language => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;

    public static string RegionName(Region region) => Language switch
    {
        "it" => region.NameIt,
        "en" => region.NameEn,
        _ => region.NameEs,
    };

    public static string RegionName(string nameEs, string nameIt, string nameEn) => Language switch
    {
        "it" => nameIt,
        "en" => nameEn,
        _ => nameEs,
    };
}

/// <summary>Recommendations arrive with the references story (US4); until then every host has none.</summary>
public static class RecommendationCounts
{
    public static int For(long hostId)
    {
        ArgumentOutOfRangeException.ThrowIfNegativeOrZero(hostId);
        return 0;
    }
}
