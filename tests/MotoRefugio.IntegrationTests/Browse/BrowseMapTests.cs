using System.Net;
using System.Text.Json;
using System.Text.RegularExpressions;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using Xunit;

namespace MotoRefugio.IntegrationTests.Browse;

public partial class BrowseMapTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static readonly string[] MapScripts = ["maplibre-gl.js", "pmtiles.js", "map.js"];

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    internal static void AssertOnlyTheMapScripts(string html)
    {
        var pins = PinsBlock().Matches(html);
        Assert.Single(pins);
        var others = ScriptTag().Matches(html).Where(m => !m.Value.Contains("id=\"city-pins\"", StringComparison.Ordinal)).ToList();
        foreach (var script in others)
        {
            Assert.Contains("src=\"/static/", script.Value, StringComparison.Ordinal);
            Assert.Contains("defer", script.Value, StringComparison.Ordinal);
            Assert.Equal(string.Empty, script.Groups["body"].Value);
        }

        Assert.Equal(1 + others.Count, Regex.Matches(html, "<script", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, TimeSpan.FromSeconds(2)).Count);
        Assert.DoesNotMatch(InlineHandler(), html);
    }

    private async Task<string> GetAsync(string url)
    {
        TestEnvironment.RequireDatabase();
        using var client = factory.CreateFormClient();
        using var response = await client.GetAsync(url, Ct);
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        return await response.Content.ReadAsStringAsync(Ct);
    }

    private async Task<City> CityAsync(string? name = null)
    {
        TestEnvironment.RequireDatabase();
        var city = await ListingTestSupport.AddCityAsync(factory);
        if (name is not null)
        {
            await using var db = factory.CreateDbContext();
            await db.Set<City>().Where(c => c.Id == city.Id).ExecuteUpdateAsync(s => s.SetProperty(c => c.Name, name), Ct);
            city.Name = name;
        }

        return city;
    }

    private async Task ListingAsync(City city, string status)
    {
        TestEnvironment.RequireDatabase();
        var host = await AuthTestSupport.AddAccountAsync(factory);
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id, l => l.Status = status));
    }

    private static string PinsRaw(string html) => PinsBlock().Match(html).Groups["json"].Value;

    private static JsonElement[] Pins(string html) => JsonDocument.Parse(PinsRaw(html)).RootElement.EnumerateArray().ToArray();

    [Theory]
    [InlineData("es")]
    [InlineData("en")]
    [InlineData("it")]
    public async Task Pins_ListApprovedCitiesOnly_WithExactlyTheSixFields(string language)
    {
        var approved = await CityAsync();
        var hidden = await CityAsync();
        await ListingAsync(approved, ListingStatuses.Approved);
        await ListingAsync(approved, ListingStatuses.Approved);
        await ListingAsync(hidden, ListingStatuses.Pending);

        var html = await GetAsync($"/{language}/browse/");

        var pins = Pins(html);
        var pin = Assert.Single(pins, p => p.GetProperty("id").GetInt64() == approved.Id);
        Assert.Equal(["count", "href", "id", "lat", "lon", "name"], pin.EnumerateObject().Select(o => o.Name).Order(StringComparer.Ordinal));
        Assert.Equal($"/{language}/cities/{approved.Id}/", pin.GetProperty("href").GetString());
        Assert.Equal(2, pin.GetProperty("count").GetInt32());
        Assert.Equal(approved.Name, pin.GetProperty("name").GetString());
        Assert.Equal(approved.Lat, pin.GetProperty("lat").GetDecimal());
        Assert.Equal(approved.Lon, pin.GetProperty("lon").GetDecimal());
        Assert.DoesNotContain(pins, p => p.GetProperty("id").GetInt64() == hidden.Id);
        Assert.DoesNotContain(hidden.Name, html, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Pins_CityNameWithMarkup_CannotCloseTheScriptBlock()
    {
        var city = await CityAsync("Evil </script><b>x</b> City");
        await ListingAsync(city, ListingStatuses.Approved);

        var html = await GetAsync("/en/browse/");

        Assert.DoesNotContain("</script", PinsRaw(html), StringComparison.OrdinalIgnoreCase);
        var pin = Assert.Single(Pins(html), p => p.GetProperty("id").GetInt64() == city.Id);
        Assert.Equal("Evil </script><b>x</b> City", pin.GetProperty("name").GetString());
        AssertOnlyTheMapScripts(html);
    }

    [Fact]
    public async Task Browse_LoadsEachMapScriptOnce_AndTheCityAndListingPagesLoadNone()
    {
        var city = await CityAsync();
        await ListingAsync(city, ListingStatuses.Approved);
        var host = await AuthTestSupport.AddAccountAsync(factory);
        var listing = ListingTestSupport.NewListing(host.Id, city.Id, l => l.Status = ListingStatuses.Approved);
        await ListingTestSupport.InsertAsync(factory, listing);

        var browse = await GetAsync("/en/browse/");
        var cityPage = await GetAsync($"/en/cities/{city.Id}/");
        var listingPage = await GetAsync($"/en/listings/{listing.Id}/");

        foreach (var script in MapScripts)
        {
            Assert.Single(Regex.Matches(browse, Regex.Escape(script), RegexOptions.CultureInvariant, TimeSpan.FromSeconds(2)));
            Assert.DoesNotContain(script, cityPage, StringComparison.Ordinal);
            Assert.DoesNotContain(script, listingPage, StringComparison.Ordinal);
        }

        Assert.DoesNotContain("<script", cityPage, StringComparison.OrdinalIgnoreCase);
        Assert.DoesNotContain("<script", listingPage, StringComparison.OrdinalIgnoreCase);
        Assert.DoesNotContain("city-pins", cityPage, StringComparison.Ordinal);
    }

    [GeneratedRegex(@"<script\b[^>]*\bid=""city-pins""[^>]*>(?<json>.*?)</script>", RegexOptions.Singleline | RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, matchTimeoutMilliseconds: 2000)]
    private static partial Regex PinsBlock();

    [GeneratedRegex(@"<script\b[^>]*>(?<body>.*?)</script>", RegexOptions.Singleline | RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, matchTimeoutMilliseconds: 2000)]
    private static partial Regex ScriptTag();

    [GeneratedRegex(@"<[^>]*\son[a-z]+\s*=", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, matchTimeoutMilliseconds: 2000)]
    private static partial Regex InlineHandler();
}
