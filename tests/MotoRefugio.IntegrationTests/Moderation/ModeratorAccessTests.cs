using System.Net;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Web;
using Xunit;

namespace MotoRefugio.IntegrationTests.Moderation;

// Every /mod/ route refuses anyone who is not a moderator in a magic-link session, including routes added later (US7).
[Trait("Category", "Constitution")]
public class ModeratorAccessTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private List<(string Method, string Url)> ModRoutes()
    {
        var problems = new List<string>();
        var routes = new SortedSet<(string, string)>();
        foreach (var endpoint in factory.Services.GetRequiredService<EndpointDataSource>().Endpoints.OfType<RouteEndpoint>())
        {
            var raw = endpoint.RoutePattern.RawText!;
            if (raw != "{lang:supportedlang}/mod" && !raw.StartsWith("{lang:supportedlang}/mod/", StringComparison.Ordinal))
            {
                continue;
            }

            var methods = endpoint.Metadata.GetMetadata<HttpMethodMetadata>()?.HttpMethods ?? [HttpMethods.Get, HttpMethods.Post];
            foreach (var url in RouteCrawler.ExpandPattern(endpoint.RoutePattern, problems))
            {
                foreach (var method in methods)
                {
                    routes.Add((method.ToUpperInvariant(), url));
                }
            }
        }

        Assert.Empty(problems);
        Assert.NotEmpty(routes);
        return [.. routes];
    }

    private static async Task<HttpResponseMessage> SendAsync(FormClient client, string method, string url)
        => method == HttpMethods.Get
            ? await client.GetAsync(url, Ct)
            : await client.PostRawAsync(url, new FormUrlEncodedContent([]), Ct);

    private async Task<FormClient> SignedInAsync(string kind, bool moderator)
    {
        var account = await AuthTestSupport.AddAccountAsync(factory, b =>
        {
            if (moderator)
            {
                b.AsModerator();
            }
        });
        var client = factory.CreateFormClient();
        using var response = await AuthTestSupport.SignInAsync(factory, client, account, kind);
        Assert.NotNull(AuthTestSupport.SessionCookie(response));
        return client;
    }

    [Fact]
    public void TheModerationArea_HasAtLeastOneRoute() => Assert.NotEmpty(Routes());

    private List<(string Method, string Url)> Routes()
    {
        TestEnvironment.RequireDatabase();
        return ModRoutes();
    }

    [Fact]
    public async Task Anonymous_IsSentToSignIn_OnEveryModRoute()
    {
        using var client = factory.CreateFormClient();
        foreach (var (method, url) in Routes())
        {
            using var response = await SendAsync(client, method, url);
            Assert.True(response.StatusCode == HttpStatusCode.Redirect, $"{method} {url}: {(int)response.StatusCode}");
            var lang = url.Split('/', StringSplitOptions.RemoveEmptyEntries)[0];
            Assert.StartsWith($"/{lang}/signin/", response.Headers.Location!.OriginalString, StringComparison.Ordinal);
        }
    }

    [Theory]
    [InlineData(SignInKinds.Magic)]
    [InlineData(SignInKinds.EmailLink)]
    public async Task NonModerator_GetsA403_OnEveryModRoute(string kind)
    {
        var routes = Routes();
        using var client = await SignedInAsync(kind, moderator: false);
        foreach (var (method, url) in routes)
        {
            using var response = await SendAsync(client, method, url);
            Assert.True(response.StatusCode == HttpStatusCode.Forbidden, $"{method} {url}: {(int)response.StatusCode}");
            Assert.Equal(string.Empty, await response.Content.ReadAsStringAsync(Ct));
        }
    }

    [Fact]
    public async Task ModeratorInAnEmailLinkSession_IsAskedForAMagicLink_OnEveryModRoute()
    {
        var routes = Routes();
        using var client = await SignedInAsync(SignInKinds.EmailLink, moderator: true);
        foreach (var (method, url) in routes)
        {
            using var response = await SendAsync(client, method, url);
            Assert.True(response.StatusCode == HttpStatusCode.Redirect, $"{method} {url}: {(int)response.StatusCode}");
            var lang = url.Split('/', StringSplitOptions.RemoveEmptyEntries)[0];
            var location = response.Headers.Location!.OriginalString;
            Assert.StartsWith($"/{lang}/signin/?", location, StringComparison.Ordinal);
            Assert.Contains("reason=moderator", location, StringComparison.Ordinal);
        }
    }

    [Fact]
    public async Task MagicSessionIssuedBeforeTheRoleWasGranted_IsAskedForAFreshMagicLink()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var client = factory.CreateFormClient();
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, account, SignInKinds.Magic);
        Assert.NotNull(AuthTestSupport.SessionCookie(signIn));
        await using (var db = factory.CreateDbContext())
        {
            await db.Set<Account>().Where(a => a.Id == account.Id)
                .ExecuteUpdateAsync(u => u.SetProperty(a => a.IsModerator, true), Ct);
        }

        using var response = await client.GetAsync("/es/mod/", Ct);
        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        var location = response.Headers.Location!.OriginalString;
        Assert.StartsWith("/es/signin/?", location, StringComparison.Ordinal);
        Assert.Contains("reason=moderator", location, StringComparison.Ordinal);
    }

    [Fact]
    public async Task ModeratorInAMagicLinkSession_SeesTheModerationHome_WithTheAreaLayout()
    {
        var routes = Routes();
        Assert.Contains(routes, r => r.Method == HttpMethods.Get && r.Url.EndsWith("/mod", StringComparison.Ordinal));
        using var client = await SignedInAsync(SignInKinds.Magic, moderator: true);
        foreach (var lang in SupportedLanguages.All)
        {
            using var response = await client.GetAsync($"/{lang}/mod/", Ct);
            Assert.Equal(HttpStatusCode.OK, response.StatusCode);
            var html = await response.Content.ReadAsStringAsync(Ct);
            Assert.Contains("<main>", html, StringComparison.Ordinal);
            Assert.DoesNotContain("/legal/privacy_notice/", html, StringComparison.Ordinal);
        }
    }

    [Fact]
    public async Task TheSignInPage_ExplainsTheMagicLinkNeed_InEveryLanguage()
    {
        TestEnvironment.RequireDatabase();
        using var client = factory.CreateFormClient();
        var messages = new HashSet<string>(StringComparer.Ordinal);
        foreach (var lang in SupportedLanguages.All)
        {
            using var plain = await client.GetAsync($"/{lang}/signin/", Ct);
            using var asked = await client.GetAsync($"/{lang}/signin/?reason=moderator", Ct);
            using var other = await client.GetAsync($"/{lang}/signin/?reason=<b>x</b>", Ct);
            var plainHtml = await plain.Content.ReadAsStringAsync(Ct);
            var askedHtml = await asked.Content.ReadAsStringAsync(Ct);
            var otherHtml = await other.Content.ReadAsStringAsync(Ct);
            Assert.Equal(HttpStatusCode.OK, asked.StatusCode);
            Assert.True(askedHtml.Length > plainHtml.Length);
            Assert.Equal(plainHtml.Length, otherHtml.Length);
            Assert.DoesNotContain("<b>x</b>", otherHtml, StringComparison.Ordinal);
            messages.Add(askedHtml);
        }

        Assert.Equal(SupportedLanguages.All.Count, messages.Count);
    }
}
