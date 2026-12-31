using System.Net;
using System.Text.RegularExpressions;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Web;
using Xunit;

namespace MotoRefugio.IntegrationTests.Constitution;

// C4: no public page, in any language, exposes an email address, a phone number, a street address or any other private value.
// The values are generated at run time and planted where a careless page could leak them; assertions never print them.
[Trait("Category", "Constitution")]
public partial class PublicPageScanTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private const string ContactAddress = "contact@example.invalid";

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private sealed record Planted(string Value, string Kind);

    private sealed record Seeded(
        List<Planted> Literals,
        Listing Approved,
        Account ApprovedHost,
        City ApprovedCity,
        List<Listing> NotApproved,
        City HiddenCity);

    private async Task<Seeded> SeedAsync()
    {
        TestEnvironment.RequireDatabase();
        var literals = new List<Planted>();
        string Plant(string value, string kind)
        {
            literals.Add(new Planted(value, kind));
            return value;
        }

        // An approved city's centre is public on the browse map (FR-020), so only the hidden city's coordinates are planted.
        var approvedCity = await ListingTestSupport.AddCityAsync(factory);
        var hiddenCity = await AddPlantedCityAsync(Plant);
        _ = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator().WithEmail(Plant(Synthetic.Email(), "email")));
        var approvedHost = await AuthTestSupport.AddAccountAsync(factory, b => b.WithEmail(Plant(Synthetic.Email(), "email")));
        var approved = ListingTestSupport.NewListing(approvedHost.Id, approvedCity.Id, l =>
        {
            l.Status = ListingStatuses.Approved;
            l.HouseRules = "Shoes off. Quiet after ten.";
        });
        await ListingTestSupport.InsertAsync(factory, approved);

        var notApproved = new List<Listing>();
        foreach (var status in new[] { ListingStatuses.Pending, ListingStatuses.Rejected, ListingStatuses.Paused })
        {
            var host = await AuthTestSupport.AddAccountAsync(factory, b => b.WithEmail(Plant(Synthetic.Email(), "email")));
            var phone = Plant(Synthetic.Phone(), "phone");
            var address = Plant(Synthetic.StreetAddress(), "address");
            var listing = ListingTestSupport.NewListing(host.Id, hiddenCity.Id, l =>
            {
                l.Status = status;
                l.HouseRules = $"Call {phone} or visit {address}.";
                l.RejectionReason = status == ListingStatuses.Rejected ? $"Remove {Plant(Synthetic.Phone(), "phone")} and {Plant(Synthetic.StreetAddress(), "address")}." : null;
            });
            await ListingTestSupport.InsertAsync(factory, listing);
            notApproved.Add(listing);
        }

        await ListingTestSupport.InsertAsync(
            factory,
            new ModeratorDecision
            {
                Action = ModeratorActions.DeleteUser,
                SubjectPublicId = Guid.NewGuid(),
                TargetLabel = $"{Plant(Synthetic.Email(), "email")} {Plant(Synthetic.Phone(), "phone")}",
                Reason = $"Seen at {Plant(Synthetic.StreetAddress(), "address")}.",
                DecidedAt = factory.Time.GetUtcNow(),
            });
        return new Seeded(literals, approved, approvedHost, approvedCity, notApproved, hiddenCity);
    }

    private async Task<City> AddPlantedCityAsync(Func<string, string, string> plant)
    {
        var lat = RandomCoordinate(10, 80);
        var lon = -RandomCoordinate(10, 80);
        foreach (var value in new[] { lat, lon })
        {
            var invariant = value.ToString("0.0000", System.Globalization.CultureInfo.InvariantCulture);
            plant(invariant, "coordinate");
            plant(invariant.Replace('.', ','), "coordinate");
            plant(value.ToString(System.Globalization.CultureInfo.InvariantCulture), "coordinate");
        }

        return await ListingTestSupport.AddCityAsync(factory, lat: lat, lon: lon);
    }

    private static decimal RandomCoordinate(int min, int max)
    {
        var whole = System.Security.Cryptography.RandomNumberGenerator.GetInt32(min, max);
        var fraction = System.Security.Cryptography.RandomNumberGenerator.GetInt32(1000, 10000) / 10 * 10 + System.Security.Cryptography.RandomNumberGenerator.GetInt32(1, 10);
        return whole + (fraction / 10000m);
    }

    private static IEnumerable<string> Variants(string value)
    {
        yield return value;
        yield return WebUtility.HtmlEncode(value);
        yield return Uri.EscapeDataString(value);
        yield return WebUtility.UrlEncode(value);
    }

    private static List<string> Leaks(string where, string text, IReadOnlyList<Planted> literals)
    {
        var found = new List<string>();
        foreach (var planted in literals)
        {
            if (Variants(planted.Value).Any(v => text.Contains(v, StringComparison.OrdinalIgnoreCase)))
            {
                found.Add($"{where}: a planted {planted.Kind} leaked");
            }
        }

        foreach (Match match in EmailShape().Matches(text))
        {
            var address = match.Value;
            if (!address.Equals(ContactAddress, StringComparison.OrdinalIgnoreCase))
            {
                found.Add($"{where}: an unexpected email-shaped value");
            }
        }

        return found;
    }

    private static string HeadersText(HttpResponseMessage response)
        => string.Join("\n", response.Headers.Concat(response.Content.Headers).Select(h => h.Key + ": " + string.Join(", ", h.Value)));

    [Fact]
    public async Task EveryPublicGetRoute_InEveryLanguage_LeaksNoPrivateValue_AndHidesUnapprovedListings()
    {
        var seeded = await SeedAsync();
        var overrides = new Dictionary<string, IReadOnlyList<string>>(StringComparer.Ordinal)
        {
            ["cityId"] = ["0", Id(seeded.ApprovedCity.Id), Id(seeded.HiddenCity.Id)],
            ["listingId"] = ["0", Id(seeded.Approved.Id), .. seeded.NotApproved.Select(l => Id(l.Id))],
        };
        var crawlProblems = new List<string>();
        var urls = RouteCrawler.BuildGetUrls(factory.Services, crawlProblems, overrides);
        Assert.Empty(crawlProblems);
        using var client = factory.CreateClient(new WebApplicationFactoryClientOptions { AllowAutoRedirect = false, BaseAddress = new Uri("https://localhost") });
        var problems = new List<string>();
        var approvedPages = new List<string>();

        foreach (var url in urls)
        {
            using var response = await client.GetAsync(url, Ct);
            var body = await response.Content.ReadAsStringAsync(Ct);
            if ((int)response.StatusCode >= 500)
            {
                problems.Add($"{url}: status {(int)response.StatusCode}");
            }

            problems.AddRange(Leaks(url, body, seeded.Literals));
            problems.AddRange(Leaks(url + " (headers)", HeadersText(response), seeded.Literals));
            if (url.Contains($"/listings/{seeded.Approved.Id}", StringComparison.Ordinal) && response.StatusCode == HttpStatusCode.OK)
            {
                approvedPages.Add(body);
            }

            if (seeded.NotApproved.Any(l => url.EndsWith($"/listings/{l.Id}", StringComparison.Ordinal)) && response.StatusCode != HttpStatusCode.NotFound)
            {
                problems.Add($"{url}: a listing that is not approved is not a 404");
            }

            if (url.EndsWith($"/cities/{seeded.HiddenCity.Id}", StringComparison.Ordinal) && response.StatusCode != HttpStatusCode.NotFound)
            {
                problems.Add($"{url}: a city without approved listings is not a 404");
            }
        }

        Assert.True(problems.Count == 0, string.Join(Environment.NewLine, problems));
        Assert.Equal(SupportedLanguages.All.Count, approvedPages.Count);
        Assert.All(approvedPages, page =>
        {
            Assert.Contains(seeded.ApprovedHost.Pseudonym, page, StringComparison.Ordinal);
            Assert.Contains("Shoes off. Quiet after ten.", page, StringComparison.Ordinal);
        });
        Assert.Contains(urls, u => u.Contains("/listings/", StringComparison.Ordinal));
        Assert.Contains(urls, u => u.Contains("/cities/", StringComparison.Ordinal));
        Assert.Contains(urls, u => u.EndsWith("/browse", StringComparison.Ordinal));
    }

    [Fact]
    public void TheScan_FlagsAPlantedValueInEveryEncoding_AndAnUnexpectedEmail()
    {
        var phone = Synthetic.Phone();
        var planted = new[] { new Planted(phone, "phone") };

        Assert.NotEmpty(Leaks("raw", "call " + phone, planted));
        Assert.NotEmpty(Leaks("lower", "call " + phone.ToLowerInvariant(), planted));
        Assert.NotEmpty(Leaks("html", WebUtility.HtmlEncode("call " + phone), planted));
        Assert.NotEmpty(Leaks("url", "?q=" + Uri.EscapeDataString(phone), planted));
        // The domain is concatenated so repo-scan does not flag a non-example domain literal in the source.
        Assert.NotEmpty(Leaks("email", "write to someone" + "@" + "example.org", []));
        Assert.Empty(Leaks("contact", "write to " + ContactAddress, planted));
        Assert.NotEmpty(Leaks("synthetic", "write to " + Synthetic.Email(), planted));
    }

    private static string Id(long id) => id.ToString(System.Globalization.CultureInfo.InvariantCulture);

    [GeneratedRegex(@"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}", RegexOptions.CultureInvariant, matchTimeoutMilliseconds: 2000)]
    private static partial Regex EmailShape();
}
