using System.Net;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.Antiforgery;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Options;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Web;
using Xunit;

namespace MotoRefugio.IntegrationTests.Constitution;

// C5: no third-party origin anywhere, and the security headers on every response. New routes are covered automatically.
public class ThirdPartyOriginTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private const string SiteCss = "/static/css/site.css";

    // Pages that need a session answer a signed-out GET with a redirect to the sign-in page; the signup page does the same without a valid pending value.
    private static readonly Dictionary<string, HttpStatusCode> ExpectedStatus = new(StringComparer.Ordinal)
    {
        ["/en/account/notifications"] = HttpStatusCode.Redirect,
        ["/es/account/notifications"] = HttpStatusCode.Redirect,
        ["/it/account/notifications"] = HttpStatusCode.Redirect,
        ["/en/account"] = HttpStatusCode.Redirect,
        ["/es/account"] = HttpStatusCode.Redirect,
        ["/it/account"] = HttpStatusCode.Redirect,
        ["/en/account/edit"] = HttpStatusCode.Redirect,
        ["/es/account/edit"] = HttpStatusCode.Redirect,
        ["/it/account/edit"] = HttpStatusCode.Redirect,
        ["/en/account/become-traveller"] = HttpStatusCode.Redirect,
        ["/es/account/become-traveller"] = HttpStatusCode.Redirect,
        ["/it/account/become-traveller"] = HttpStatusCode.Redirect,
        ["/en/listings/0/request"] = HttpStatusCode.Redirect,
        ["/es/listings/0/request"] = HttpStatusCode.Redirect,
        ["/it/listings/0/request"] = HttpStatusCode.Redirect,
        ["/en/signup"] = HttpStatusCode.Redirect,
        ["/es/signup"] = HttpStatusCode.Redirect,
        ["/it/signup"] = HttpStatusCode.Redirect,
        ["/en/mod"] = HttpStatusCode.Redirect,
        ["/es/mod"] = HttpStatusCode.Redirect,
        ["/it/mod"] = HttpStatusCode.Redirect,
        ["/en/listing/new"] = HttpStatusCode.Redirect,
        ["/es/listing/new"] = HttpStatusCode.Redirect,
        ["/it/listing/new"] = HttpStatusCode.Redirect,
        ["/en/listing/edit"] = HttpStatusCode.Redirect,
        ["/es/listing/edit"] = HttpStatusCode.Redirect,
        ["/it/listing/edit"] = HttpStatusCode.Redirect,
        ["/en/listing/pause"] = HttpStatusCode.Redirect,
        ["/es/listing/pause"] = HttpStatusCode.Redirect,
        ["/it/listing/pause"] = HttpStatusCode.Redirect,
        ["/en/listing/resume"] = HttpStatusCode.Redirect,
        ["/es/listing/resume"] = HttpStatusCode.Redirect,
        ["/it/listing/resume"] = HttpStatusCode.Redirect,
        ["/en/listing/delete"] = HttpStatusCode.Redirect,
        ["/es/listing/delete"] = HttpStatusCode.Redirect,
        ["/it/listing/delete"] = HttpStatusCode.Redirect,
        ["/en/mod/listings/pending"] = HttpStatusCode.Redirect,
        ["/es/mod/listings/pending"] = HttpStatusCode.Redirect,
        ["/it/mod/listings/pending"] = HttpStatusCode.Redirect,
        ["/en/mod/switch"] = HttpStatusCode.Redirect,
        ["/es/mod/switch"] = HttpStatusCode.Redirect,
        ["/it/mod/switch"] = HttpStatusCode.Redirect,
        ["/en/mod/listings/1/approve"] = HttpStatusCode.Redirect,
        ["/es/mod/listings/1/approve"] = HttpStatusCode.Redirect,
        ["/it/mod/listings/1/approve"] = HttpStatusCode.Redirect,
        ["/en/mod/listings/1/reject"] = HttpStatusCode.Redirect,
        ["/es/mod/listings/1/reject"] = HttpStatusCode.Redirect,
        ["/it/mod/listings/1/reject"] = HttpStatusCode.Redirect,
        ["/en/mod/users/sample-pseudonym/consents"] = HttpStatusCode.Redirect,
        ["/es/mod/users/sample-pseudonym/consents"] = HttpStatusCode.Redirect,
        ["/it/mod/users/sample-pseudonym/consents"] = HttpStatusCode.Redirect,
        ["/en/cities/0"] = HttpStatusCode.NotFound,
        ["/en/listings/0"] = HttpStatusCode.NotFound,
        ["/es/cities/0"] = HttpStatusCode.NotFound,
        ["/es/listings/0"] = HttpStatusCode.NotFound,
        ["/it/cities/0"] = HttpStatusCode.NotFound,
        ["/it/listings/0"] = HttpStatusCode.NotFound,
    };

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private HttpClient Client()
    {
        TestEnvironment.RequireDatabase();
        return factory.CreateClient(new WebApplicationFactoryClientOptions { AllowAutoRedirect = false, BaseAddress = new Uri("https://localhost") });
    }

    [Fact]
    public async Task EveryGetRoute_InEveryLanguage_HasNoForeignOriginAndTheSecurityHeaders()
    {
        using var client = Client();
        var problems = new List<string>();
        var urls = RouteCrawler.BuildGetUrls(factory.Services, problems);
        var stylesheets = new SortedSet<string>(StringComparer.Ordinal) { SiteCss };

        foreach (var url in urls)
        {
            using var response = await client.GetAsync(url, Ct);
            var body = await response.Content.ReadAsStringAsync(Ct);
            if ((int)response.StatusCode >= 500)
            {
                problems.Add($"{url}: status {(int)response.StatusCode}");
            }

            if (!StatusIsExpected(url, response))
            {
                problems.Add($"{url}: unexpected status {(int)response.StatusCode}; a sample route value may be wrong or the page is broken");
            }

            problems.AddRange(Check(url, response, body));
            if (IsHtml(response))
            {
                stylesheets.UnionWith(OriginScanner.LocalStylesheets(body));
            }
        }

        foreach (var sheet in stylesheets)
        {
            using var response = await client.GetAsync(sheet, Ct);
            var css = await response.Content.ReadAsStringAsync(Ct);
            if (response.StatusCode != HttpStatusCode.OK)
            {
                problems.Add($"{sheet}: status {(int)response.StatusCode}");
            }

            problems.AddRange(AssertHeaders(sheet, response));
            problems.AddRange(OriginScanner.ScanCss(css).Select(f => $"{sheet}: {f}"));
        }

        Assert.True(problems.Count == 0, string.Join(Environment.NewLine, problems));
    }

    [Fact]
    public void AppAntiforgery_IsRegisteredInTheRealApp()
    {
        TestEnvironment.RequireDatabase();
        var options = factory.Services.GetRequiredService<IOptions<AntiforgeryOptions>>().Value;
        OriginScannerTests.AssertAntiforgeryCookie(options.Cookie);
    }

    [Theory]
    [InlineData("/es/this-route-does-not-exist")]
    [InlineData("/nothing-here")]
    [InlineData(SiteCss)]
    public async Task NotFoundAndStaticResponses_CarryTheSecurityHeaders(string url)
    {
        using var client = Client();
        using var response = await client.GetAsync(url, Ct);
        var problems = AssertHeaders(url, response);
        Assert.True(problems.Count == 0, string.Join(Environment.NewLine, problems));
    }

    private static bool StatusIsExpected(string url, HttpResponseMessage response)
    {
        if (ExpectedStatus.TryGetValue(url, out var expected))
        {
            return response.StatusCode == expected;
        }

        if (response.StatusCode == HttpStatusCode.OK)
        {
            return true;
        }

        return url == "/" && (int)response.StatusCode is >= 300 and < 400
            && response.Headers.Location is { IsAbsoluteUri: false };
    }

    private static bool IsHtml(HttpResponseMessage response)
        => response.Content.Headers.ContentType?.MediaType == "text/html";

    private static List<string> Check(string url, HttpResponseMessage response, string body)
    {
        var problems = AssertHeaders(url, response);
        problems.AddRange(OriginScanner.ScanHeaders(AllHeaders(response)).Select(f => $"{url}: {f}"));
        if (IsHtml(response))
        {
            problems.AddRange(OriginScanner.ScanHtml(body, url.Contains("/legal/", StringComparison.Ordinal)).Select(f => $"{url}: {f}"));
        }

        return problems;
    }

    private static IEnumerable<KeyValuePair<string, IEnumerable<string>>> AllHeaders(HttpResponseMessage response)
        => response.Headers.Concat(response.Content.Headers);

    private static List<string> AssertHeaders(string url, HttpResponseMessage response)
    {
        var problems = new List<string>();
        Expect(problems, url, response, "Content-Security-Policy", SecurityHeadersMiddleware.ContentSecurityPolicy);
        Expect(problems, url, response, "Referrer-Policy", SecurityHeadersMiddleware.ReferrerPolicy);
        Expect(problems, url, response, "X-Content-Type-Options", SecurityHeadersMiddleware.ContentTypeOptions);
        return problems;
    }

    private static void Expect(List<string> problems, string url, HttpResponseMessage response, string name, string expected)
    {
        if (!response.Headers.TryGetValues(name, out var values))
        {
            problems.Add($"{url}: missing header {name}");
            return;
        }

        var all = values.ToList();
        if (all.Count != 1 || all[0] != expected)
        {
            problems.Add($"{url}: header {name} is not exactly the contract value ({all.Count} value(s))");
        }
    }
}
