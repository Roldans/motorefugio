using System.Net;
using System.Text.RegularExpressions;
using Microsoft.AspNetCore.Mvc.Testing;

namespace MotoRefugio.IntegrationTests.Infrastructure;

// A no-JavaScript browser stand-in: keeps cookies, does not follow redirects, reads the antiforgery token from the page.
public sealed partial class FormClient : IDisposable
{
    public const string TokenField = "__RequestVerificationToken";

    private readonly HttpClient _http;

    public FormClient(WebApplicationFactory<Program> factory)
    {
        _http = factory.CreateClient(new WebApplicationFactoryClientOptions
        {
            HandleCookies = true,
            AllowAutoRedirect = false,
            BaseAddress = new Uri("https://localhost"),
        });
    }

    public Task<HttpResponseMessage> GetAsync(string url, CancellationToken ct) => _http.GetAsync(url, ct);

    public async Task<HttpResponseMessage> HeadAsync(string url, CancellationToken ct)
    {
        using var request = new HttpRequestMessage(HttpMethod.Head, url);
        return await _http.SendAsync(request, ct);
    }

    public async Task<string> GetTokenAsync(string formPageUrl, CancellationToken ct)
    {
        using var page = await _http.GetAsync(formPageUrl, ct);
        if (page.StatusCode != HttpStatusCode.OK)
        {
            throw new InvalidOperationException($"GET {formPageUrl} returned {(int)page.StatusCode}.");
        }

        var html = await page.Content.ReadAsStringAsync(ct);
        return ExtractToken(html)
            ?? throw new InvalidOperationException($"No {TokenField} input found on {formPageUrl}.");
    }

    public async Task<HttpResponseMessage> PostFormAsync(
        string formPageUrl, IEnumerable<KeyValuePair<string, string>> fields, string? postUrl, CancellationToken ct)
    {
        var token = await GetTokenAsync(formPageUrl, ct);
        var all = new List<KeyValuePair<string, string>>(fields) { new(TokenField, token) };
        return await PostFormWithoutTokenAsync(postUrl ?? formPageUrl, all, ct);
    }

    // Posts exactly the given fields; for negative tests.
    public async Task<HttpResponseMessage> PostFormWithoutTokenAsync(
        string postUrl, IEnumerable<KeyValuePair<string, string>> fields, CancellationToken ct)
    {
        using var content = new FormUrlEncodedContent(fields);
        return await _http.PostAsync(postUrl, content, ct);
    }

    // Posts the content as is, with no antiforgery token and no field added; for one-click and other token-less posts.
    public Task<HttpResponseMessage> PostRawAsync(string url, HttpContent content, CancellationToken ct)
        => _http.PostAsync(url, content, ct);

    public static string? ExtractToken(string html)
    {
        foreach (Match input in InputTag().Matches(html))
        {
            var tag = input.Value;
            var name = AttributeValue(tag, "name");
            if (string.Equals(name, TokenField, StringComparison.Ordinal))
            {
                return AttributeValue(tag, "value");
            }
        }

        return null;
    }

    public void Dispose() => _http.Dispose();

    private static string? AttributeValue(string tag, string attribute)
    {
        var match = Regex.Match(
            tag,
            $@"\s{attribute}\s*=\s*(?:""([^""]*)""|'([^']*)')",
            RegexOptions.IgnoreCase | RegexOptions.CultureInvariant,
            TimeSpan.FromSeconds(2));
        return match.Success ? WebUtility.HtmlDecode(match.Groups[1].Success ? match.Groups[1].Value : match.Groups[2].Value) : null;
    }

    [GeneratedRegex(@"<input\b[^>]*>", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, matchTimeoutMilliseconds: 2000)]
    private static partial Regex InputTag();
}
