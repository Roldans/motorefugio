using System.Net;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MimeKit;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Listings;
using MotoRefugio.Web.Mail;
using MotoRefugio.Web.Web;
using Xunit;

namespace MotoRefugio.IntegrationTests.Constitution;

// C21: moderator rights exist only in a session made from a magic link. An email sign-in link never grants them (FR-048),
// and the emails to the moderator carry no sign-in link.
[Trait("Category", "Constitution")]
public class ModeratorSessionTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private InMemoryEmailSender Outbox => factory.Services.GetRequiredService<InMemoryEmailSender>();

    private List<(string Method, string Url)> ModRoutes()
    {
        TestEnvironment.RequireDatabase();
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
        Assert.Contains(routes, r => r.Item2.EndsWith("/mod/listings/pending", StringComparison.Ordinal));
        Assert.Contains(routes, r => r.Item2.EndsWith("/consents", StringComparison.Ordinal));
        return [.. routes];
    }

    private static async Task<HttpResponseMessage> SendAsync(FormClient client, string method, string url)
        => method == HttpMethods.Get
            ? await client.GetAsync(url, Ct)
            : await client.PostRawAsync(url, new FormUrlEncodedContent([]), Ct);

    private async Task<FormClient> SignedInAsync(Account account, string kind)
    {
        var client = factory.CreateFormClient();
        using var response = await AuthTestSupport.SignInAsync(factory, client, account, kind);
        Assert.NotNull(AuthTestSupport.SessionCookie(response));
        return client;
    }

    [Fact]
    public async Task EveryModRoute_RefusesTheModeratorsOwnEmailLinkSession_AndAsksForAMagicLink()
    {
        var routes = ModRoutes();
        var moderator = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator());
        using var client = await SignedInAsync(moderator, SignInKinds.EmailLink);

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

    [Theory]
    [InlineData(SignInKinds.Magic)]
    [InlineData(SignInKinds.EmailLink)]
    public async Task EveryModRoute_RefusesANonModerator_With403(string kind)
    {
        var routes = ModRoutes();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var client = await SignedInAsync(account, kind);

        foreach (var (method, url) in routes)
        {
            using var response = await SendAsync(client, method, url);
            Assert.True(response.StatusCode == HttpStatusCode.Forbidden, $"{method} {url}: {(int)response.StatusCode}");
        }
    }

    [Fact]
    public async Task TheModeratorsMagicLinkSession_GetsIn()
    {
        ModRoutes();
        var moderator = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator());
        using var client = await SignedInAsync(moderator, SignInKinds.Magic);

        foreach (var url in new[] { "/es/mod/", "/es/mod/listings/pending/" })
        {
            using var response = await client.GetAsync(url, Ct);
            Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        }
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task E02_ReachesTheModerator_WithAPlainLinkAndNoSignInLink(bool moderatorAlsoHostsAListing)
    {
        TestEnvironment.RequireDatabase();
        var moderator = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator().WithInterfaceLanguage("it"));
        var city = await ListingTestSupport.AddCityAsync(factory);
        var host = await AuthTestSupport.AddAccountAsync(factory);
        var creator = moderatorAlsoHostsAListing ? moderator : host;
        var before = Outbox.Sent.Count(m => To(m, moderator));

        using (var scope = factory.Services.CreateScope())
        {
            var service = scope.ServiceProvider.GetRequiredService<ListingService>();
            var result = await service.CreateAsync(
                creator.Id, new ListingInput(city.Id, true, false, false, 2, 3, "Quiet after ten.", true), true, Ct);
            Assert.True(result.Succeeded);
        }

        var received = Outbox.Sent.Where(m => To(m, moderator)).Skip(before).ToList();
        var mail = Assert.Single(received);
        foreach (var body in new[] { mail.HtmlBody, mail.TextBody })
        {
            Assert.DoesNotContain("/s/", body, StringComparison.Ordinal);
            Assert.Contains("https://localhost/it/mod/listings/pending/", body, StringComparison.Ordinal);
        }

        Assert.DoesNotContain("/account/", mail.HtmlBody, StringComparison.Ordinal);
        await using var db = factory.CreateDbContext();
        Assert.False(await db.Set<SignInLink>().AnyAsync(l => l.AccountId == moderator.Id, Ct));
    }

    [Fact(Skip = "Enabled in T111 (#28): the report email E03 does not exist yet.")]
    public void E03_ContainsNoSignInLink()
    {
        // T111 renders E03 for the moderator and asserts that neither its HTML nor its text contains "/s/" (C21, FR-048).
    }

    private static bool To(MimeMessage message, Account account) => message.To.Mailboxes.Any(b => b.Address == account.Email);
}
