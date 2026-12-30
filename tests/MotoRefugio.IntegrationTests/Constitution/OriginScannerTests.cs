using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Antiforgery;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Options;
using MotoRefugio.Web.Web;
using Xunit;

namespace MotoRefugio.IntegrationTests.Constitution;

// No database needed: scanner negative controls and the antiforgery cookie configuration.
public class OriginScannerTests
{
    [Theory]
    [InlineData("<img src=\"https://x.test/a.png\">")]
    [InlineData("<img src='http://x.test/a.png'>")]
    [InlineData("<script src=//x.test/a.js></script>")]
    [InlineData("<link rel=\"stylesheet\" href=\"//x.test/a.css\">")]
    [InlineData("<form action=\"https://x.test/post\" method=\"post\"></form>")]
    [InlineData("<img srcset=\"/a.png 1x, https://x.test/b.png 2x\">")]
    [InlineData("<video poster=\"wss://x.test/p\"></video>")]
    [InlineData("<div style=\"background:url(//x.test/a)\"></div>")]
    [InlineData("<style>@import url('https://x.test/a.css');</style>")]
    [InlineData("<style>a{background:url(\"https://x.test/a.png\")}</style>")]
    [InlineData("<a href=\"https://x.test/\">out</a>")]
    [InlineData("<a href=\"&#104;ttps://x.test/\">out</a>")]
    [InlineData("<a href=\"/\\x.test\">out</a>")]
    [InlineData("<a href=\"\\/x.test\">out</a>")]
    [InlineData("<svg><use xlink:href=\"https://x.test/s.svg#i\"></use></svg>")]
    [InlineData("<link imagesrcset=\"https://x.test/a.png 1x\">")]
    [InlineData("<meta http-equiv=\"refresh\" content=\"0;url=https://x.test/\">")]
    public void ScanHtml_FlagsForeignOrigins(string html)
        => Assert.NotEmpty(OriginScanner.ScanHtml(html, legalPage: false));

    [Theory]
    [InlineData("<a href=\"/es/legal/terms/\">x</a><img src=\"/static/a.png\"><img src=\"data:image/png;base64,AAAA\">")]
    [InlineData("<link rel=\"stylesheet\" href=\"/static/css/site.css\"><form action=\"/es/\" method=\"post\"></form>")]
    [InlineData("<p>see https://x.test/ in text</p><a href=\"mailto:a@example.invalid\">m</a>")]
    [InlineData("<div style=\"background:url(/static/a.png)\"></div>")]
    [InlineData("<a href=\"/es/?a=1&amp;b=2\">x</a><svg><use xlink:href=\"/static/s.svg#i\"></use></svg><link imagesrcset=\"/a.png 1x\">")]
    [InlineData("<meta http-equiv=\"refresh\" content=\"5;url=/es/\"><meta charset=\"utf-8\">")]
    public void ScanHtml_AcceptsSameOriginTargets(string html)
        => Assert.Empty(OriginScanner.ScanHtml(html, legalPage: false));

    [Fact]
    public void ScanHtml_LegalAllowlistAppliesOnlyToAnchorsOnLegalPages()
    {
        const string link = "<a href=\"https://allowed.example.invalid/\">x</a>";
        const string image = "<img src=\"https://allowed.example.invalid/a.png\">";
        Assert.NotEmpty(OriginScanner.ScanHtml(link, legalPage: true));
        Assert.NotEmpty(OriginScanner.ScanHtml(link, legalPage: false));
        Assert.NotEmpty(OriginScanner.ScanHtml(image, legalPage: true));
    }

    [Theory]
    [InlineData("url(//x.test/a)")]
    [InlineData("url( 'https://x.test/a' )")]
    [InlineData("@import \"https://x.test/a.css\";")]
    [InlineData("@import url(//x.test/a.css);")]
    public void ScanCss_FlagsForeignOrigins(string css)
        => Assert.NotEmpty(OriginScanner.ScanCss(css));

    [Theory]
    [InlineData("a{background:url(/static/a.png)}")]
    [InlineData("a{background:url(data:image/png;base64,AAAA)}")]
    [InlineData("@import \"/static/other.css\";")]
    public void ScanCss_AcceptsLocalTargets(string css)
        => Assert.Empty(OriginScanner.ScanCss(css));

    [Theory]
    [InlineData("Location", "https://x.test/a")]
    [InlineData("Location", "//x.test/a")]
    [InlineData("Link", "<//x.test/a.css>; rel=preload")]
    [InlineData("Refresh", "0; url=http://x.test/")]
    public void ScanHeaders_FlagsAbsoluteUrls(string name, string value)
    {
        var headers = new[] { new KeyValuePair<string, IEnumerable<string>>(name, [value]) };
        Assert.NotEmpty(OriginScanner.ScanHeaders(headers));
    }

    [Theory]
    [InlineData("Location", "/es/")]
    [InlineData("Set-Cookie", "mr_af=x; path=/; samesite=strict; httponly; secure")]
    [InlineData("Content-Security-Policy", SecurityHeadersMiddleware.ContentSecurityPolicy)]
    public void ScanHeaders_AcceptsLocalValues(string name, string value)
    {
        var headers = new[] { new KeyValuePair<string, IEnumerable<string>>(name, [value]) };
        Assert.Empty(OriginScanner.ScanHeaders(headers));
    }

    [Fact]
    public void Antiforgery_CookieIsHttpOnlySecureStrictAndSession()
    {
        using var provider = new ServiceCollection().AddDataProtection().Services.AddAppAntiforgery().BuildServiceProvider();
        AssertAntiforgeryCookie(provider.GetRequiredService<IOptions<AntiforgeryOptions>>().Value.Cookie);
    }

    internal static void AssertAntiforgeryCookie(CookieBuilder cookie)
    {
        Assert.Equal("mr_af", cookie.Name);
        Assert.True(cookie.HttpOnly);
        Assert.Equal(CookieSecurePolicy.Always, cookie.SecurePolicy);
        Assert.Equal(SameSiteMode.Strict, cookie.SameSite);
        Assert.Null(cookie.Expiration);
        Assert.Null(cookie.MaxAge);
    }

    [Fact]
    public void Middleware_ExposesTheExactContractValues()
    {
        Assert.Equal(
            "default-src 'self'; img-src 'self' data: blob:; worker-src 'self' blob:; style-src 'self'; script-src 'self'; frame-ancestors 'none'; form-action 'self'",
            SecurityHeadersMiddleware.ContentSecurityPolicy);
        Assert.Equal("same-origin", SecurityHeadersMiddleware.ReferrerPolicy);
        Assert.Equal("nosniff", SecurityHeadersMiddleware.ContentTypeOptions);
    }
}
