using System.Net;
using System.Text.RegularExpressions;
using Microsoft.AspNetCore.Mvc.Testing;
using MotoRefugio.IntegrationTests.Infrastructure;
using Xunit;

namespace MotoRefugio.IntegrationTests;

public class LocalizationTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static readonly string[] Languages = ["es", "it", "en"];
    private static readonly string[] Documents = ["privacy_notice", "cookie_notice", "terms", "community_rules"];

    public static TheoryData<string> LanguageData => new(Languages);

    public static TheoryData<string, string> DocumentData
    {
        get
        {
            var data = new TheoryData<string, string>();
            foreach (var document in Documents)
            {
                foreach (var language in Languages)
                {
                    data.Add(document, language);
                }
            }

            return data;
        }
    }

    private HttpClient NoRedirectClient()
    {
        TestEnvironment.RequireDatabase();
        return factory.CreateClient(new WebApplicationFactoryClientOptions { AllowAutoRedirect = false });
    }

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private static async Task<(HttpResponseMessage Response, string Body)> GetAsync(HttpClient client, string url, string? acceptLanguage = null)
    {
        using var request = new HttpRequestMessage(HttpMethod.Get, url);
        if (acceptLanguage is not null)
        {
            request.Headers.TryAddWithoutValidation("Accept-Language", acceptLanguage);
        }

        var response = await client.SendAsync(request, Ct);
        return (response, await response.Content.ReadAsStringAsync(Ct));
    }

    [Theory]
    [InlineData("it-IT", "/it/")]
    [InlineData("en-GB", "/en/")]
    [InlineData("fr", "/es/")]
    [InlineData(null, "/es/")]
    [InlineData("es;q=0", "/es/")]
    [InlineData("es;q=0,it;q=0.4", "/it/")]
    public async Task Root_RedirectsByAcceptLanguage(string? header, string expected)
    {
        using var client = NoRedirectClient();
        var (response, _) = await GetAsync(client, "/", header);
        using (response)
        {
            Assert.Equal(HttpStatusCode.Found, response.StatusCode);
            Assert.Equal(expected, response.Headers.Location?.OriginalString);
            Assert.Contains("Accept-Language", response.Headers.Vary);
            Assert.False(response.Headers.Contains("Set-Cookie"));
        }
    }

    [Fact]
    public async Task Homes_AreLocalisedWithDistinctHeadings()
    {
        using var client = NoRedirectClient();
        var headings = new HashSet<string>();
        foreach (var language in Languages)
        {
            var (response, body) = await GetAsync(client, $"/{language}/");
            using (response)
            {
                Assert.Equal(HttpStatusCode.OK, response.StatusCode);
                Assert.False(response.Headers.Contains("Set-Cookie"));
                Assert.Contains($"<html lang=\"{language}\">", body, StringComparison.Ordinal);
                var match = Regex.Match(body, "<h1>(.*?)</h1>");
                Assert.True(match.Success);
                Assert.True(headings.Add(match.Groups[1].Value), "Headings must differ per language.");
            }
        }
    }

    [Fact]
    public async Task UnsupportedLanguage_IsNotFound()
    {
        using var client = NoRedirectClient();
        var (response, _) = await GetAsync(client, "/fr/");
        using (response)
        {
            Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        }
    }

    [Theory]
    [MemberData(nameof(LanguageData))]
    public async Task Footer_LinksStayInTheCurrentLanguage(string language)
    {
        using var client = NoRedirectClient();
        foreach (var url in new[] { $"/{language}/", $"/{language}/legal/privacy_notice/" })
        {
            var (response, body) = await GetAsync(client, url);
            using (response)
            {
                Assert.Equal(HttpStatusCode.OK, response.StatusCode);
                foreach (var document in Documents)
                {
                    Assert.Contains($"href=\"/{language}/legal/{document}/\"", body, StringComparison.Ordinal);
                }

                Assert.Contains($"href=\"/{language}/report/\"", body, StringComparison.Ordinal);
            }
        }
    }

    [Fact]
    public async Task LegalPages_LatestVersionWithoutATextIsNotFoundButDraftStillRenders()
    {
        using var client = NoRedirectClient();
        await using var db = factory.CreateDbContext();
        var extra = new MotoRefugio.Web.Data.Entities.LegalTextVersion
        {
            Document = "terms",
            Version = "v-no-partial",
            PublishedOn = new DateOnly(2099, 1, 1),
        };
        db.Add(extra);
        await db.SaveChangesAsync(Ct);
        try
        {
            var (missing, _) = await GetAsync(client, "/es/legal/terms/");
            using (missing)
            {
                Assert.Equal(HttpStatusCode.NotFound, missing.StatusCode);
            }

            var (draft, _) = await GetAsync(client, "/es/legal/terms/draft/");
            using (draft)
            {
                Assert.Equal(HttpStatusCode.OK, draft.StatusCode);
            }
        }
        finally
        {
            db.Remove(extra);
            await db.SaveChangesAsync(CancellationToken.None);
        }
    }

    [Theory]
    [MemberData(nameof(DocumentData))]
    public async Task LegalPages_RenderTheDraftWithTheReviewMarker(string document, string language)
    {
        using var client = NoRedirectClient();
        foreach (var url in new[] { $"/{language}/legal/{document}/", $"/{language}/legal/{document}/draft/" })
        {
            var (response, body) = await GetAsync(client, url);
            using (response)
            {
                Assert.Equal(HttpStatusCode.OK, response.StatusCode);
                Assert.False(response.Headers.Contains("Set-Cookie"));
                Assert.Contains("TODO(LEGAL_REVIEW)", body, StringComparison.Ordinal);
                Assert.Contains("draft-notice", body, StringComparison.Ordinal);
                Assert.Contains($"<html lang=\"{language}\">", body, StringComparison.Ordinal);
            }
        }
    }

    [Theory]
    [InlineData("/es/legal/unknown/")]
    [InlineData("/es/legal/privacy_notice/v99/")]
    [InlineData("/es/legal/privacy_notice/bad%20version/")]
    [InlineData("/fr/legal/privacy_notice/")]
    [InlineData("/ES/")]
    [InlineData("/es/legal/terms/..x/")]
    [InlineData("/es/legal/terms/-x/")]
    [InlineData("/es/legal/terms/%2e%2e/")]
    public async Task LegalPages_UnknownTargetsAreNotFound(string url)
    {
        using var client = NoRedirectClient();
        var (response, _) = await GetAsync(client, url);
        using (response)
        {
            Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        }
    }

    [Fact]
    public async Task Stylesheet_IsSelfContained()
    {
        using var client = NoRedirectClient();
        var (old, _) = await GetAsync(client, "/css/site.css");
        using (old)
        {
            Assert.Equal(HttpStatusCode.NotFound, old.StatusCode);
        }

        var (response, css) = await GetAsync(client, "/static/css/site.css");
        using (response)
        {
            Assert.Equal(HttpStatusCode.OK, response.StatusCode);
            Assert.DoesNotContain("url(", css, StringComparison.OrdinalIgnoreCase);
            Assert.DoesNotContain("@import", css, StringComparison.OrdinalIgnoreCase);
            Assert.DoesNotContain("http", css, StringComparison.OrdinalIgnoreCase);
            Assert.Contains("system-ui", css, StringComparison.Ordinal);
        }
    }
}
