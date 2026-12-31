using System.Net;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MimeKit;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Listings;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.IntegrationTests.Listings;

// US1 scenarios 4 to 8 end to end over HTTP: create, review, publish, pause, edit and delete. No requests exist yet (FR-056).
public class ListingLifecycleTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private const string AccountUrl = "/es/account/";
    private const string PendingUrl = "/es/mod/listings/pending/";

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private InMemoryEmailSender Outbox => factory.Services.GetRequiredService<InMemoryEmailSender>();

    private sealed record Setup(FormClient Host, FormClient Moderator, Account HostAccount, Account ModeratorAccount, City City, City OtherCity);

    private async Task<Setup> ArrangeAsync()
    {
        TestEnvironment.RequireDatabase();
        var hostAccount = await AuthTestSupport.AddAccountAsync(factory);
        var moderatorAccount = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator());
        var city = await ListingTestSupport.AddCityAsync(factory);
        var other = await ListingTestSupport.AddCityAsync(factory);
        var host = factory.CreateFormClient();
        var moderator = factory.CreateFormClient();
        Assert.NotNull(AuthTestSupport.SessionCookie(await AuthTestSupport.SignInAsync(factory, host, hostAccount)));
        Assert.NotNull(AuthTestSupport.SessionCookie(await AuthTestSupport.SignInAsync(factory, moderator, moderatorAccount)));
        return new Setup(host, moderator, hostAccount, moderatorAccount, city, other);
    }

    private static List<KeyValuePair<string, string>> Fields(long cityId, string houseRules, bool bikeSpace = true) =>
    [
        new("CityId", cityId.ToString(System.Globalization.CultureInfo.InvariantCulture)),
        new("OffersSofa", "true"),
        new("MaxPeople", "2"),
        new("MaxNights", "3"),
        new("HouseRules", houseRules),
        new("BikeSpace", bikeSpace ? "true" : "false"),
    ];

    private static async Task<HttpResponseMessage> CreateAsync(Setup s, string houseRules)
    {
        var fields = Fields(s.City.Id, houseRules);
        fields.Add(new("Consent", "true"));
        return await s.Host.PostFormAsync("/es/listing/new/", fields, null, Ct);
    }

    private static Task<HttpResponseMessage> EditAsync(Setup s, long cityId, string houseRules, bool bikeSpace = true)
        => s.Host.PostFormAsync("/es/listing/edit/", Fields(cityId, houseRules, bikeSpace), null, Ct);

    private async Task<Listing> ListingOfAsync(Account host)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<Listing>().AsNoTracking().SingleAsync(l => l.HostId == host.Id, Ct);
    }

    private static Task<HttpResponseMessage> Decide(Setup s, Listing listing, string action, string? reason = null)
    {
        var fields = new List<KeyValuePair<string, string>> { new("reviewToken", ListingModerationService.ReviewToken(listing.CityId, listing.HouseRules)) };
        if (reason is not null)
        {
            fields.Add(new("reason", reason));
        }

        return s.Moderator.PostFormAsync(PendingUrl, fields, $"/es/mod/listings/{listing.Id}/{action}/", Ct);
    }

    private static Task<HttpResponseMessage> PostAccountButtonAsync(Setup s, string action)
        => s.Host.PostFormAsync(AccountUrl, [], $"/es/listing/{action}/", Ct);

    private async Task<string> BodyAsync(FormClient client, string url, HttpStatusCode expected = HttpStatusCode.OK)
    {
        using var response = await client.GetAsync(url, Ct);
        Assert.Equal(expected, response.StatusCode);
        return await response.Content.ReadAsStringAsync(Ct);
    }

    private async Task AssertPublishedAsync(Setup s, Listing listing, bool published)
    {
        var status = published ? HttpStatusCode.OK : HttpStatusCode.NotFound;
        using var anonymous = factory.CreateFormClient();
        var browse = await BodyAsync(anonymous, "/es/browse/");
        Assert.Equal(published, browse.Contains($"/es/cities/{listing.CityId}/", StringComparison.Ordinal));
        var cityPage = await BodyAsync(anonymous, $"/es/cities/{listing.CityId}/", status);
        Assert.Equal(published, cityPage.Contains(s.HostAccount.Pseudonym, StringComparison.Ordinal));
        await BodyAsync(anonymous, $"/es/listings/{listing.Id}/", status);
    }

    private static bool SentTo(MimeMessage m, Account account) => m.To.Mailboxes.Any(b => b.Address == account.Email);

    private int MailCount(Account account) => Outbox.Sent.Count(m => SentTo(m, account));

    private async Task AssertStatusAsync(Account host, string status)
        => Assert.Equal(status, (await ListingOfAsync(host)).Status);

    [Fact]
    public async Task CreateReviewRejectResubmitApprovePauseResume_FollowsTheStoryEndToEnd()
    {
        var s = await ArrangeAsync();
        using var host = s.Host;
        using var moderator = s.Moderator;

        using var created = await CreateAsync(s, "Quiet after ten.");

        Assert.Equal(HttpStatusCode.Redirect, created.StatusCode);
        var listing = await ListingOfAsync(s.HostAccount);
        Assert.Equal(ListingStatuses.Pending, listing.Status);
        await AssertPublishedAsync(s, listing, published: false);
        var review = Assert.Single(Outbox.Sent, m => SentTo(m, s.ModeratorAccount));
        Assert.Contains(PendingUrl, review.HtmlBody, StringComparison.Ordinal);
        Assert.DoesNotContain("/s/", review.HtmlBody, StringComparison.Ordinal);

        using var rejected = await Decide(s, listing, "reject", "Please describe the space in more detail.");

        Assert.Equal(HttpStatusCode.Redirect, rejected.StatusCode);
        await AssertStatusAsync(s.HostAccount, ListingStatuses.Rejected);
        Assert.Contains("Please describe the space in more detail.", await BodyAsync(s.Host, AccountUrl), StringComparison.Ordinal);
        var rejection = Assert.Single(Outbox.Sent, m => SentTo(m, s.HostAccount) && m.HtmlBody?.Contains("Please describe", StringComparison.Ordinal) == true);
        Assert.Contains("Please describe the space in more detail.", rejection.HtmlBody, StringComparison.Ordinal);
        await AssertPublishedAsync(s, listing, published: false);

        using var resubmitted = await EditAsync(s, s.City.Id, "Quiet after ten. Two dogs live here.");

        Assert.Equal(HttpStatusCode.Redirect, resubmitted.StatusCode);
        await AssertStatusAsync(s.HostAccount, ListingStatuses.Pending);
        Assert.Equal(2, MailCount(s.ModeratorAccount));
        var pending = await ListingOfAsync(s.HostAccount);

        using var approved = await Decide(s, pending, "approve");

        Assert.Equal(HttpStatusCode.Redirect, approved.StatusCode);
        await AssertStatusAsync(s.HostAccount, ListingStatuses.Approved);
        await AssertPublishedAsync(s, pending, published: true);
        var sentBefore = Outbox.Sent.Count;

        using var paused = await PostAccountButtonAsync(s, "pause");

        Assert.Equal(HttpStatusCode.Redirect, paused.StatusCode);
        await AssertStatusAsync(s.HostAccount, ListingStatuses.Paused);
        await AssertPublishedAsync(s, pending, published: false);

        using var resumed = await PostAccountButtonAsync(s, "resume");

        Assert.Equal(HttpStatusCode.Redirect, resumed.StatusCode);
        await AssertStatusAsync(s.HostAccount, ListingStatuses.Approved);
        await AssertPublishedAsync(s, pending, published: true);
        Assert.Equal(sentBefore, Outbox.Sent.Count);
        Assert.Equal(2, MailCount(s.ModeratorAccount));
    }

    [Fact]
    public async Task EditingTheCityOrTheHouseRules_SendsAnApprovedListingBackToReview_AndHidesIt()
    {
        var s = await ArrangeAsync();
        using var host = s.Host;
        using var moderator = s.Moderator;
        using var created = await CreateAsync(s, "Quiet after ten.");
        using var approve = await Decide(s, await ListingOfAsync(s.HostAccount), "approve");
        var approved = await ListingOfAsync(s.HostAccount);
        Assert.Equal(ListingStatuses.Approved, approved.Status);
        var moderatorMails = MailCount(s.ModeratorAccount);

        using var housekeeping = await EditAsync(s, s.City.Id, approved.HouseRules, bikeSpace: false);

        Assert.Equal(HttpStatusCode.Redirect, housekeeping.StatusCode);
        await AssertStatusAsync(s.HostAccount, ListingStatuses.Approved);
        Assert.Equal(moderatorMails, MailCount(s.ModeratorAccount));

        using var rules = await EditAsync(s, s.City.Id, "Quiet after eleven.", bikeSpace: false);

        Assert.Equal(HttpStatusCode.Redirect, rules.StatusCode);
        await AssertStatusAsync(s.HostAccount, ListingStatuses.Pending);
        await AssertPublishedAsync(s, approved, published: false);
        Assert.Equal(moderatorMails + 1, MailCount(s.ModeratorAccount));

        using var approveAgain = await Decide(s, await ListingOfAsync(s.HostAccount), "approve");
        await AssertStatusAsync(s.HostAccount, ListingStatuses.Approved);

        using var city = await EditAsync(s, s.OtherCity.Id, "Quiet after eleven.", bikeSpace: false);

        Assert.Equal(HttpStatusCode.Redirect, city.StatusCode);
        await AssertStatusAsync(s.HostAccount, ListingStatuses.Pending);
        Assert.Equal(s.OtherCity.Id, (await ListingOfAsync(s.HostAccount)).CityId);
        await AssertPublishedAsync(s, await ListingOfAsync(s.HostAccount), published: false);
        Assert.Equal(moderatorMails + 2, MailCount(s.ModeratorAccount));
    }

    [Fact]
    public async Task DeletingTheListing_RemovesTheRow_KeepsTheAccount_AndAllowsANewListing()
    {
        var s = await ArrangeAsync();
        using var host = s.Host;
        using var moderator = s.Moderator;
        using var created = await CreateAsync(s, "Quiet after ten.");
        var listing = await ListingOfAsync(s.HostAccount);
        using var approve = await Decide(s, listing, "approve");

        using var deleted = await s.Host.PostFormAsync("/es/listing/delete/", [], null, Ct);

        Assert.Equal(HttpStatusCode.Redirect, deleted.StatusCode);
        await using (var db = factory.CreateDbContext())
        {
            Assert.False(await db.Set<Listing>().AnyAsync(l => l.HostId == s.HostAccount.Id, Ct));
            Assert.True(await db.Set<Account>().AnyAsync(a => a.Id == s.HostAccount.Id, Ct));
        }

        await AssertPublishedAsync(s, listing, published: false);
        using var again = await CreateAsync(s, "Quiet after midnight.");
        Assert.Equal(HttpStatusCode.Redirect, again.StatusCode);
        await AssertStatusAsync(s.HostAccount, ListingStatuses.Pending);
    }
}
