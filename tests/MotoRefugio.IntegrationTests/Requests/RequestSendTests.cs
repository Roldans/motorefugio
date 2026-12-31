using System.Globalization;
using System.Net;
using System.Text.RegularExpressions;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MimeKit;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.IntegrationTests.Requests;

// US2: a traveller sends a request (T074). The rule limits themselves are in the Constitution tests (C2, C11, C17, C18, C19).
public partial class RequestSendTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private DateOnly Today => factory.Time.TodayInMadrid();

    private InMemoryEmailSender Outbox => factory.Services.GetRequiredService<InMemoryEmailSender>();

    private async Task<(FormClient Client, Account Traveller, Account Host, Listing Listing)> ArrangeAsync(
        Action<AccountBuilder>? configureHost = null, Action<Listing>? configureListing = null)
    {
        TestEnvironment.RequireDatabase();
        var traveller = await RequestTestSupport.AddTravellerAsync(factory);
        var (host, listing) = await RequestTestSupport.AddApprovedListingAsync(factory, configureHost, configureListing);
        var client = await RequestTestSupport.SignedInClientAsync(factory, traveller);
        return (client, traveller, host, listing);
    }

    private List<KeyValuePair<string, string>> ValidFields(string? message = "We ride in on a quiet evening.")
        => RequestTestSupport.Fields(Today.AddDays(10), Today.AddDays(12), 2, message);

    private static bool SentTo(MimeMessage m, Account account) => m.To.Mailboxes.Any(b => b.Address == account.Email);

    [Fact]
    public async Task Post_Valid_SavesAPendingRequest_AndRedirectsToTheAccountPage()
    {
        var (client, traveller, host, listing) = await ArrangeAsync();
        using var _ = client;
        var before = factory.Time.GetUtcNow();

        using var response = await RequestTestSupport.PostRequestAsync(client, listing.Id, ValidFields());

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        Assert.Equal("/es/account/", response.Headers.Location?.OriginalString);
        var saved = Assert.Single(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id));
        Assert.Equal(ContactRequestStates.Pending, saved.State);
        Assert.Equal(host.Id, saved.HostId);
        Assert.Equal(listing.Id, saved.ListingId);
        Assert.Equal(Today.AddDays(10), saved.ArrivalOn);
        Assert.Equal(Today.AddDays(12), saved.DepartureOn);
        Assert.Equal(2, saved.People);
        Assert.Equal("We ride in on a quiet evening.", saved.Message);
        Assert.Equal(before, saved.SentAt);
        Assert.False(saved.HostSharesEmail);
        Assert.False(saved.TravellerSharesEmail);
    }

    [Fact]
    public async Task Post_Valid_WritesARequestSentAbuseEntry_WithAHashedKeyAndNoRawId()
    {
        var (client, traveller, _, listing) = await ArrangeAsync();
        using var _c = client;

        using var response = await RequestTestSupport.PostRequestAsync(client, listing.Id, ValidFields());

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        using var scope = factory.Services.CreateScope();
        var expected = scope.ServiceProvider.GetRequiredService<AbuseLog>().HashFor(traveller.Id.ToString(CultureInfo.InvariantCulture));
        await using var db = factory.CreateDbContext();
        var entries = await db.Set<AbuseLogEntry>().AsNoTracking().Where(e => e.Kind == AbuseKinds.RequestSent && e.KeyHash == expected).ToListAsync(Ct);
        var entry = Assert.Single(entries);
        Assert.Equal(32, entry.KeyHash.Length);
        Assert.Equal(factory.Time.GetUtcNow(), entry.CreatedAt);
    }

    [Theory]
    [InlineData("it", "Nuova richiesta di ospitalit")]
    [InlineData("en", "New request to stay")]
    [InlineData("es", "Nueva solicitud de alojamiento")]
    public async Task Post_Valid_EmailsTheHostInTheirLanguage_WithOnlyTheFr027Data(string language, string subjectStart)
    {
        var (client, traveller, host, listing) = await ArrangeAsync(h => h.WithInterfaceLanguage(language).WithLanguages(language));
        using var _c = client;
        var before = Outbox.Sent.Count;

        using var response = await RequestTestSupport.PostRequestAsync(client, listing.Id, ValidFields("Hello <b>host</b>, see you soon."));

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        var mail = Assert.Single(Outbox.Sent.Skip(before), m => SentTo(m, host));
        Assert.StartsWith(subjectStart, mail.Subject, StringComparison.Ordinal);
        var html = mail.HtmlBody ?? string.Empty;
        Assert.Contains(traveller.Pseudonym, html, StringComparison.Ordinal);
        Assert.Contains(RequestTestSupport.Iso(Today.AddDays(10)), html, StringComparison.Ordinal);
        Assert.Contains(RequestTestSupport.Iso(Today.AddDays(12)), html, StringComparison.Ordinal);
        Assert.Contains("Hello &lt;b&gt;host&lt;/b&gt;, see you soon.", html, StringComparison.Ordinal);
        Assert.DoesNotContain(traveller.Email, html, StringComparison.Ordinal);
        Assert.DoesNotContain(traveller.Email, mail.ToString() ?? string.Empty, StringComparison.Ordinal);
        Assert.Matches(SignInPath(), html);
        Assert.DoesNotContain(Outbox.Sent.Skip(before), m => SentTo(m, traveller));
    }

    [Fact]
    public async Task Get_ShowsTheDatesMessageAndOnlyThePeopleChoicesUpToTheMaximum_WithTheLimitsInTheHelpText()
    {
        var (client, _, _, listing) = await ArrangeAsync(configureListing: l => { l.MaxPeople = 3; l.MaxNights = 4; });
        using var _c = client;

        using var response = await client.GetAsync(RequestTestSupport.FormUrl(listing.Id), Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Contains("no-store", response.Headers.CacheControl?.ToString(), StringComparison.Ordinal);
        var html = await response.Content.ReadAsStringAsync(Ct);
        Assert.Equal(["1", "2", "3"], OptionValues().Matches(html).Select(m => m.Groups[1].Value));
        foreach (var name in new[] { "Arrival", "Departure", "People", "Message" })
        {
            Assert.Contains($"name=\"{name}\"", html, StringComparison.Ordinal);
        }

        Assert.Contains("hasta 4 noches y 3 personas", html, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Get_CapsThePeopleChoicesAtFive_WhateverTheListingAllows()
    {
        var (client, _, _, listing) = await ArrangeAsync(configureListing: l => l.MaxPeople = 5);
        using var _c = client;

        using var response = await client.GetAsync(RequestTestSupport.FormUrl(listing.Id), Ct);

        var html = await response.Content.ReadAsStringAsync(Ct);
        Assert.Equal(["1", "2", "3", "4", "5"], OptionValues().Matches(html).Select(m => m.Groups[1].Value));
    }

    [Theory]
    [InlineData("pending")]
    [InlineData("rejected")]
    [InlineData("paused")]
    public async Task Post_ToAListingThatIsNotApproved_IsRefusedAsNotAvailable_AndSavesNothing(string status)
    {
        var (client, traveller, _, listing) = await ArrangeAsync(configureListing: l =>
        {
            l.Status = status;
            l.RejectionReason = status == ListingStatuses.Rejected ? "Needs more detail." : null;
        });
        using var _c = client;
        var mails = Outbox.Sent.Count;

        using var get = await client.GetAsync(RequestTestSupport.FormUrl(listing.Id), Ct);
        using var post = await RequestTestSupport.PostRequestAsync(client, listing.Id, ValidFields());

        Assert.Equal(HttpStatusCode.NotFound, get.StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, post.StatusCode);
        Assert.Contains("Este anuncio no est", await post.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        Assert.Empty(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id));
        Assert.Equal(mails, Outbox.Sent.Count);
    }

    [Fact]
    public async Task Post_ToAListingThatDoesNotExist_IsRefusedAsNotAvailable()
    {
        var (client, traveller, _, _) = await ArrangeAsync();
        using var _c = client;

        using var post = await RequestTestSupport.PostRequestAsync(client, long.MaxValue, ValidFields());

        Assert.Equal(HttpStatusCode.NotFound, post.StatusCode);
        Assert.Empty(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id));
    }

    [Fact]
    public async Task Post_ToTheTravellersOwnListing_IsRefused_AndSavesNothing()
    {
        TestEnvironment.RequireDatabase();
        var (host, listing) = await RequestTestSupport.AddApprovedListingAsync(factory, b => b.AsTraveller(RequestTestSupport.Bike()));
        using var client = await RequestTestSupport.SignedInClientAsync(factory, host);

        using var post = await RequestTestSupport.PostRequestAsync(client, listing.Id, ValidFields());

        Assert.Equal(HttpStatusCode.NotFound, post.StatusCode);
        Assert.Empty(await RequestTestSupport.RequestsOfAsync(factory, host.Id));
    }

    [Fact]
    public async Task Post_ByATravellerBlockedByTheListingsHost_LooksExactlyLikeAnUnavailableListing_AndSavesNothing()
    {
        var (client, traveller, host, listing) = await ArrangeAsync();
        using var _c = client;
        using var unavailable = await RequestTestSupport.PostRequestAsync(client, long.MaxValue, ValidFields());
        var unavailableBody = Normalise(await unavailable.Content.ReadAsStringAsync(Ct));
        await ListingTestSupport.InsertAsync(factory, new Block { BlockerId = host.Id, BlockedId = traveller.Id });
        var mails = Outbox.Sent.Count;

        using var get = await client.GetAsync(RequestTestSupport.FormUrl(listing.Id), Ct);
        using var post = await RequestTestSupport.PostRequestAsync(client, listing.Id, ValidFields());

        Assert.Equal(HttpStatusCode.NotFound, get.StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, post.StatusCode);
        Assert.Equal(unavailableBody, Normalise(await post.Content.ReadAsStringAsync(Ct)));
        Assert.Empty(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id));
        Assert.Equal(mails, Outbox.Sent.Count);
    }

    [Fact]
    public async Task Post_ByAnAccountThatIsNotATraveller_IsRefused_AndSavesNothing()
    {
        TestEnvironment.RequireDatabase();
        var hostOnly = await AuthTestSupport.AddAccountAsync(factory);
        var (_, listing) = await RequestTestSupport.AddApprovedListingAsync(factory);
        using var client = await RequestTestSupport.SignedInClientAsync(factory, hostOnly);
        var mails = Outbox.Sent.Count;

        using var get = await client.GetAsync(RequestTestSupport.FormUrl(listing.Id), Ct);
        using var post = await RequestTestSupport.PostRequestAsync(client, listing.Id, ValidFields());

        Assert.Equal(HttpStatusCode.Forbidden, get.StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, post.StatusCode);
        Assert.Contains("/es/account/become-traveller/", await post.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        Assert.Empty(await RequestTestSupport.RequestsOfAsync(factory, hostOnly.Id));
        Assert.Equal(mails, Outbox.Sent.Count);
    }

    [Fact]
    public async Task Post_WithoutASession_GoesToSignIn_AndSavesNothing()
    {
        TestEnvironment.RequireDatabase();
        var (_, listing) = await RequestTestSupport.AddApprovedListingAsync(factory);
        var before = await RequestTestSupport.CountRequestsAsync(factory);
        using var anonymous = factory.CreateFormClient();

        using var post = await anonymous.PostFormWithoutTokenAsync(RequestTestSupport.FormUrl(listing.Id), ValidFields(), Ct);

        Assert.NotEqual(HttpStatusCode.OK, post.StatusCode);
        Assert.Equal(before, await RequestTestSupport.CountRequestsAsync(factory));
    }

    [Fact]
    public async Task Post_WithoutAnAntiforgeryToken_IsRefused_AndSavesNothing()
    {
        var (client, traveller, _, listing) = await ArrangeAsync();
        using var _c = client;

        using var post = await client.PostFormWithoutTokenAsync(RequestTestSupport.FormUrl(listing.Id), ValidFields(), Ct);

        Assert.Equal(HttpStatusCode.BadRequest, post.StatusCode);
        Assert.Empty(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id));
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("   ")]
    public async Task Post_WithoutAMessage_IsRefusedWithAMessageError_AndSavesNothing(string? message)
    {
        var (client, traveller, host, listing) = await ArrangeAsync();
        using var _c = client;
        var mails = Outbox.Sent.Count;

        using var post = await RequestTestSupport.PostRequestAsync(client, listing.Id, ValidFields(message));

        Assert.Equal(HttpStatusCode.OK, post.StatusCode);
        Assert.Contains("de 1 a 500 caracteres", await post.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        Assert.Empty(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id));
        Assert.DoesNotContain(Outbox.Sent.Skip(mails), m => SentTo(m, host));
    }

    [Fact]
    public async Task Post_WithAMessageOf500Characters_IsAccepted_AndOf501IsRefused()
    {
        var (client, traveller, _, listing) = await ArrangeAsync();
        using var _c = client;

        using var tooLong = await RequestTestSupport.PostRequestAsync(client, listing.Id, ValidFields(new string('a', 501)));
        Assert.Equal(HttpStatusCode.OK, tooLong.StatusCode);
        Assert.Empty(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id));

        using var exact = await RequestTestSupport.PostRequestAsync(client, listing.Id, ValidFields(new string('a', 500)));
        Assert.Equal(HttpStatusCode.Redirect, exact.StatusCode);
        Assert.Single(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id));
    }

    [Fact]
    public async Task Post_WithAnUnreadableDate_IsRefused_AndSavesNothing()
    {
        var (client, traveller, _, listing) = await ArrangeAsync();
        using var _c = client;
        var fields = ValidFields();
        fields.RemoveAll(f => f.Key == "Arrival");
        fields.Add(new("Arrival", "tomorrow"));

        using var post = await RequestTestSupport.PostRequestAsync(client, listing.Id, fields);

        Assert.Equal(HttpStatusCode.OK, post.StatusCode);
        Assert.Contains("role=\"alert\"", await post.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        Assert.Empty(await RequestTestSupport.RequestsOfAsync(factory, traveller.Id));
    }

    [Fact]
    public async Task TheAccountPage_ListsTheRequestForBothParties_WithPseudonymsAndNoEmailAddresses()
    {
        var (client, traveller, host, listing) = await ArrangeAsync();
        using var _c = client;
        using var sent = await RequestTestSupport.PostRequestAsync(client, listing.Id, ValidFields());
        Assert.Equal(HttpStatusCode.Redirect, sent.StatusCode);
        using var hostClient = await RequestTestSupport.SignedInClientAsync(factory, host);

        var travellerPage = await BodyAsync(client, "/es/account/");
        var hostPage = await BodyAsync(hostClient, "/es/account/");

        Assert.Contains(host.Pseudonym, travellerPage, StringComparison.Ordinal);
        Assert.Contains("esperando respuesta", travellerPage, StringComparison.Ordinal);
        Assert.Contains(traveller.Pseudonym, hostPage, StringComparison.Ordinal);
        Assert.Contains("esperando respuesta", hostPage, StringComparison.Ordinal);
        Assert.DoesNotContain(traveller.Email, hostPage, StringComparison.Ordinal);
        Assert.DoesNotContain(host.Email, travellerPage, StringComparison.Ordinal);
    }

    [Fact]
    public async Task TheListingPage_OffersTheFormToSignedInUsers_AndASignInPromptToVisitors()
    {
        var (client, _, _, listing) = await ArrangeAsync();
        using var _c = client;
        using var anonymous = factory.CreateFormClient();
        var url = $"/es/listings/{listing.Id.ToString(CultureInfo.InvariantCulture)}/";

        var signedIn = await BodyAsync(client, url);
        var visitor = await BodyAsync(anonymous, url);

        Assert.Contains($"href=\"{RequestTestSupport.FormUrl(listing.Id)}\"", signedIn, StringComparison.Ordinal);
        Assert.DoesNotContain("/request/", visitor, StringComparison.Ordinal);
        Assert.Contains("href=\"/es/signin/\"", visitor, StringComparison.Ordinal);
    }

    private static async Task<string> BodyAsync(FormClient client, string url)
    {
        using var response = await client.GetAsync(url, Ct);
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        return await response.Content.ReadAsStringAsync(Ct);
    }

    // The antiforgery token differs per response; the rest of the page must be identical.
    private static string Normalise(string html) => Token().Replace(html, string.Empty);

    [GeneratedRegex("<option value=\"(\\d+)\"", RegexOptions.CultureInvariant, matchTimeoutMilliseconds: 2000)]
    private static partial Regex OptionValues();

    [GeneratedRegex("/s/[A-Za-z0-9_-]+", RegexOptions.CultureInvariant, matchTimeoutMilliseconds: 2000)]
    private static partial Regex SignInPath();

    [GeneratedRegex("<input[^>]*__RequestVerificationToken[^>]*>", RegexOptions.CultureInvariant, matchTimeoutMilliseconds: 2000)]
    private static partial Regex Token();
}
