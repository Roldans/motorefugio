using System.Net;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using Xunit;

namespace MotoRefugio.IntegrationTests.Browse;

public class BrowsePagesTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private async Task<string> GetAsync(string url, HttpStatusCode expected = HttpStatusCode.OK)
    {
        TestEnvironment.RequireDatabase();
        using var client = factory.CreateFormClient();
        using var response = await client.GetAsync(url, Ct);
        Assert.Equal(expected, response.StatusCode);
        return await response.Content.ReadAsStringAsync(Ct);
    }

    private async Task<Listing> AddListingAsync(Account host, City city, string status, Action<Listing>? configure = null)
    {
        var listing = ListingTestSupport.NewListing(host.Id, city.Id, l =>
        {
            l.Status = status;
            l.RejectionReason = status == ListingStatuses.Rejected ? "Needs more detail." : null;
            configure?.Invoke(l);
        });
        await ListingTestSupport.InsertAsync(factory, listing);
        return listing;
    }

    private async Task<string> RegionNameAsync(City city)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<Region>().AsNoTracking().Where(r => r.Id == city.RegionId).Select(r => r.NameEn).SingleAsync(Ct);
    }

    private async Task<City> CityAsync(string country = "ES", long? regionId = null)
    {
        TestEnvironment.RequireDatabase();
        return await ListingTestSupport.AddCityAsync(factory, country: country, regionId: regionId);
    }

    private async Task<Account> HostAsync(Action<AccountBuilder>? configure = null)
    {
        TestEnvironment.RequireDatabase();
        return await AuthTestSupport.AddAccountAsync(factory, configure);
    }

    [Theory]
    [InlineData("es", "Espa")]
    [InlineData("en", "Spain")]
    [InlineData("it", "Spagna")]
    public async Task Browse_GroupsByCountryAndRegion_WithCountsAndCityLinks_AndOnlyApprovedListings(string language, string spain)
    {
        TestEnvironment.RequireDatabase();
        var cityA = await CityAsync();
        var cityB = await CityAsync(regionId: cityA.RegionId);
        var cityIt = await CityAsync(country: "IT");
        var cityHidden = await CityAsync();
        await AddListingAsync(await HostAsync(), cityA, ListingStatuses.Approved);
        await AddListingAsync(await HostAsync(), cityA, ListingStatuses.Approved);
        await AddListingAsync(await HostAsync(), cityA, ListingStatuses.Paused);
        await AddListingAsync(await HostAsync(), cityA, ListingStatuses.Pending);
        await AddListingAsync(await HostAsync(), cityB, ListingStatuses.Approved);
        await AddListingAsync(await HostAsync(), cityIt, ListingStatuses.Approved);
        await AddListingAsync(await HostAsync(), cityHidden, ListingStatuses.Pending);
        await AddListingAsync(await HostAsync(), cityHidden, ListingStatuses.Rejected);
        var regionName = await RegionNameAsync(cityA);

        var html = await GetAsync($"/{language}/browse/");

        Assert.DoesNotContain("<script", html, StringComparison.OrdinalIgnoreCase);
        Assert.Contains(spain, html, StringComparison.Ordinal);
        Assert.True(html.IndexOf(spain, StringComparison.Ordinal) < html.IndexOf(regionName, StringComparison.Ordinal));
        Assert.Contains($"{regionName} (", html, StringComparison.Ordinal);
        Assert.Contains($"href=\"/{language}/cities/{cityA.Id}/\">{cityA.Name}</a> (2 ", html, StringComparison.Ordinal);
        Assert.Contains($"href=\"/{language}/cities/{cityB.Id}/\">{cityB.Name}</a> (1 ", html, StringComparison.Ordinal);
        Assert.Contains($"{regionName} (3 ", html, StringComparison.Ordinal);
        Assert.Contains($"href=\"/{language}/cities/{cityIt.Id}/\"", html, StringComparison.Ordinal);
        Assert.DoesNotContain(cityHidden.Name, html, StringComparison.Ordinal);
        Assert.True(
            html.IndexOf("href=\"/" + language + "/cities/" + cityA.Id, StringComparison.Ordinal)
            < html.IndexOf("href=\"/" + language + "/cities/" + cityIt.Id, StringComparison.Ordinal));
    }

    [Fact]
    public async Task City_ListsOnlyApprovedListings_WithLinks()
    {
        var city = await CityAsync();
        var approvedHost = await HostAsync();
        var pausedHost = await HostAsync();
        var pendingHost = await HostAsync();
        var approved = await AddListingAsync(approvedHost, city, ListingStatuses.Approved, l => l.MaxPeople = 4);
        await AddListingAsync(pausedHost, city, ListingStatuses.Paused);
        await AddListingAsync(pendingHost, city, ListingStatuses.Pending);

        var html = await GetAsync($"/es/cities/{city.Id}/");

        Assert.Contains(city.Name, html, StringComparison.Ordinal);
        Assert.Contains(approvedHost.Pseudonym, html, StringComparison.Ordinal);
        Assert.Contains($"href=\"/es/listings/{approved.Id}/\"", html, StringComparison.Ordinal);
        Assert.DoesNotContain(pausedHost.Pseudonym, html, StringComparison.Ordinal);
        Assert.DoesNotContain(pendingHost.Pseudonym, html, StringComparison.Ordinal);
        Assert.DoesNotContain("<script", html, StringComparison.OrdinalIgnoreCase);
    }

    [Fact]
    public async Task City_WithNoApprovedListing_OrUnknown_Is404()
    {
        var city = await CityAsync();
        await AddListingAsync(await HostAsync(), city, ListingStatuses.Pending);
        var empty = await CityAsync();

        await GetAsync($"/es/cities/{city.Id}/", HttpStatusCode.NotFound);
        await GetAsync($"/es/cities/{empty.Id}/", HttpStatusCode.NotFound);
        await GetAsync("/es/cities/0/", HttpStatusCode.NotFound);
    }

    [Theory]
    [InlineData(ListingStatuses.Pending)]
    [InlineData(ListingStatuses.Rejected)]
    [InlineData(ListingStatuses.Paused)]
    public async Task Listing_NotApproved_Is404(string status)
    {
        var city = await CityAsync();
        var listing = await AddListingAsync(await HostAsync(), city, status);

        await GetAsync($"/es/listings/{listing.Id}/", HttpStatusCode.NotFound);
    }

    [Fact]
    public async Task Listing_Unknown_Is404()
    {
        await GetAsync("/es/listings/0/", HttpStatusCode.NotFound);
        await GetAsync("/es/listings/999999999/", HttpStatusCode.NotFound);
    }

    [Fact]
    public async Task Listing_ShowsTheFr021Fields_AndNothingPrivate()
    {
        var host = await HostAsync(b => b.WithLanguages("es", "it"));
        var city = await CityAsync();
        var listing = await AddListingAsync(host, city, ListingStatuses.Approved, l =>
        {
            l.OffersRoom = true;
            l.MaxPeople = 3;
            l.MaxNights = 5;
            l.BikeSpace = true;
            l.HouseRules = "Shoes off. <b>Quiet</b> after ten.";
        });

        var html = await GetAsync($"/es/listings/{listing.Id}/");

        Assert.Contains(host.Pseudonym, html, StringComparison.Ordinal);
        Assert.Contains(city.Name, html, StringComparison.Ordinal);
        var text = WebUtility.HtmlDecode(html);
        Assert.Contains("Sofá, Habitación", text, StringComparison.Ordinal);
        Assert.Contains("Shoes off. &lt;b&gt;Quiet&lt;/b&gt; after ten.", html, StringComparison.Ordinal);
        Assert.DoesNotContain("<b>Quiet</b>", html, StringComparison.Ordinal);
        Assert.Contains("<dd>5</dd>", html, StringComparison.Ordinal);
        Assert.Contains("<dd>0</dd>", html, StringComparison.Ordinal);
        Assert.Contains("Español", text, StringComparison.Ordinal);
        Assert.Contains("Italiano", text, StringComparison.Ordinal);
        Assert.DoesNotContain(host.Email, html, StringComparison.OrdinalIgnoreCase);
        Assert.DoesNotContain("40.4168", html, StringComparison.Ordinal);
        Assert.DoesNotContain("-3.7038", html, StringComparison.Ordinal);
        Assert.DoesNotContain("<script", html, StringComparison.OrdinalIgnoreCase);
        var maxPeople = text.IndexOf("Máximo 3 personas.", StringComparison.Ordinal);
        var placeholder = text.IndexOf("solicitudes de alojamiento", StringComparison.Ordinal);
        Assert.True(maxPeople >= 0 && placeholder > maxPeople);
        Assert.DoesNotContain("/request", html, StringComparison.OrdinalIgnoreCase);
    }
}
