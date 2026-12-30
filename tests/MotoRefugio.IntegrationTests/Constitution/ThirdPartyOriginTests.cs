using System.Net;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.Routing;
using Microsoft.AspNetCore.Routing.Patterns;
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

    private static readonly string[] Documents = ["privacy_notice", "cookie_notice", "terms", "community_rules"];

    private static readonly Dictionary<string, HttpStatusCode> ExpectedStatus = new(StringComparer.Ordinal);

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private HttpClient Client()
    {
        TestEnvironment.RequireDatabase();
        return factory.CreateClient(new WebApplicationFactoryClientOptions { AllowAutoRedirect = false });
    }

    [Fact]
    public async Task EveryGetRoute_InEveryLanguage_HasNoForeignOriginAndTheSecurityHeaders()
    {
        using var client = Client();
        var problems = new List<string>();
        var urls = BuildCrawlUrls(problems);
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

    private List<string> BuildCrawlUrls(List<string> problems)
    {
        var endpoints = factory.Services.GetRequiredService<EndpointDataSource>().Endpoints.OfType<RouteEndpoint>();
        var urls = new SortedSet<string>(StringComparer.Ordinal);
        foreach (var endpoint in endpoints)
        {
            var methods = endpoint.Metadata.GetMetadata<HttpMethodMetadata>();
            if (methods is not null && !methods.HttpMethods.Contains(HttpMethods.Get, StringComparer.OrdinalIgnoreCase))
            {
                continue;
            }

            urls.UnionWith(Expand(endpoint.RoutePattern, problems));
        }

        return [.. urls];
    }

    private static IEnumerable<string> Expand(RoutePattern pattern, List<string> problems)
    {
        var paths = new List<string> { string.Empty };
        foreach (var segment in pattern.PathSegments)
        {
            var variants = new List<string> { string.Empty };
            var dropped = false;
            foreach (var part in segment.Parts)
            {
                switch (part)
                {
                    case RoutePatternLiteralPart literal:
                        variants = [.. variants.Select(v => v + literal.Content)];
                        break;
                    case RoutePatternParameterPart parameter:
                        var values = ValuesFor(parameter.Name);
                        if (values.Count == 0 && !parameter.IsOptional)
                        {
                            problems.Add($"{pattern.RawText}: no sample value for required parameter '{parameter.Name}'. Add it to ValuesFor.");
                            return [];
                        }

                        var next = variants.SelectMany(v => values.Select(value => v + value)).ToList();
                        if (parameter.IsOptional)
                        {
                            next.AddRange(variants);
                            dropped = segment.Parts.Count == 1;
                        }

                        variants = next;
                        break;
                    default:
                        problems.Add($"{pattern.RawText}: unsupported route part {part.GetType().Name}.");
                        return [];
                }
            }

            paths = [.. paths.SelectMany(p => variants.Select(v => dropped && v.Length == 0 ? p : p + "/" + v))];
        }

        return paths.Select(p => p.Length == 0 ? "/" : p).Distinct(StringComparer.Ordinal);
    }

    private static List<string> ValuesFor(string parameter) => parameter switch
    {
        SupportedLanguages.RouteKey => [.. SupportedLanguages.All],
        "document" => [.. Documents],
        "version" => ["draft"],
        _ => [],
    };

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
