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

public class ListingServiceTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private InMemoryEmailSender Outbox => factory.Services.GetRequiredService<InMemoryEmailSender>();

    private static ListingInput Input(long cityId, Func<ListingInput, ListingInput>? change = null)
    {
        var input = new ListingInput(cityId, true, false, false, 2, 3, "Quiet after ten.", true);
        return change is null ? input : change(input);
    }

    private async Task<T> WithServiceAsync<T>(Func<ListingService, Task<T>> action)
    {
        using var scope = factory.Services.CreateScope();
        return await action(scope.ServiceProvider.GetRequiredService<ListingService>());
    }

    private static bool SentTo(MimeMessage m, Account account) => m.To.Mailboxes.Any(b => b.Address == account.Email);

    private async Task<(Account Host, Account Moderator, City City)> ArrangeAsync()
    {
        TestEnvironment.RequireDatabase();
        var host = await AuthTestSupport.AddAccountAsync(factory);
        var moderator = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator().WithInterfaceLanguage("en"));
        var city = await ListingTestSupport.AddCityAsync(factory);
        return (host, moderator, city);
    }

    private async Task<Listing> LoadAsync(long hostId)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<Listing>().AsNoTracking().SingleAsync(l => l.HostId == hostId, Ct);
    }

    private async Task SetStatusAsync(long hostId, string status, string? reason = null)
    {
        await using var db = factory.CreateDbContext();
        await db.Set<Listing>().Where(l => l.HostId == hostId).ExecuteUpdateAsync(
            u => u.SetProperty(l => l.Status, status).SetProperty(l => l.RejectionReason, reason), Ct);
    }

    [Fact]
    public async Task Create_StoresAPendingListing_AndTheSeparateConsent()
    {
        var (host, moderator, city) = await ArrangeAsync();

        var result = await WithServiceAsync(s => s.CreateAsync(host.Id, Input(city.Id), true, Ct));

        Assert.True(result.Succeeded);
        var listing = await LoadAsync(host.Id);
        Assert.Equal(ListingStatuses.Pending, listing.Status);
        Assert.Equal(city.Id, listing.CityId);
        await using var db = factory.CreateDbContext();
        var consent = await db.Set<ConsentRecord>().AsNoTracking().SingleAsync(c => c.AccountId == host.Id && c.Kind == "listing_publication", Ct);
        var privacy = await db.Set<LegalTextVersion>().AsNoTracking().Where(v => v.Document == "privacy_notice")
            .OrderByDescending(v => v.PublishedOn).ThenByDescending(v => v.Id).Select(v => v.Id).FirstAsync(Ct);
        Assert.Equal(privacy, consent.LegalTextVersionId);
        Assert.Equal(1, Outbox.Sent.Count(m => SentTo(m, moderator)));
    }

    [Fact]
    public async Task Create_RefusesBadInput_AndWritesNothing()
    {
        var (host, _, city) = await ArrangeAsync();
        var closed = await ListingTestSupport.AddCityAsync(factory, regionOpen: false);
        var cases = new (ListingInput Input, bool Consent, string Field)[]
        {
            (Input(closed.Id), true, ListingFields.City),
            (Input(0), true, ListingFields.City),
            (Input(city.Id, i => i with { OffersSofa = false }), true, ListingFields.Offers),
            (Input(city.Id, i => i with { MaxPeople = 0 }), true, ListingFields.MaxPeople),
            (Input(city.Id, i => i with { MaxPeople = 6 }), true, ListingFields.MaxPeople),
            (Input(city.Id, i => i with { MaxNights = 0 }), true, ListingFields.MaxNights),
            (Input(city.Id, i => i with { MaxNights = 8 }), true, ListingFields.MaxNights),
            (Input(city.Id, i => i with { HouseRules = "   " }), true, ListingFields.HouseRules),
            (Input(city.Id, i => i with { HouseRules = new string('x', 1001) }), true, ListingFields.HouseRules),
            (Input(city.Id), false, ListingFields.Consent),
        };

        foreach (var (input, consent, field) in cases)
        {
            var result = await WithServiceAsync(s => s.CreateAsync(host.Id, input, consent, Ct));
            Assert.Equal(ListingOutcome.Invalid, result.Outcome);
            Assert.Contains(field, result.Errors);
        }

        await using var db = factory.CreateDbContext();
        Assert.False(await db.Set<Listing>().AnyAsync(l => l.HostId == host.Id, Ct));
        Assert.False(await db.Set<ConsentRecord>().AnyAsync(c => c.AccountId == host.Id && c.Kind == "listing_publication", Ct));
    }

    [Fact]
    public async Task Create_SecondListing_IsRefused()
    {
        var (host, _, city) = await ArrangeAsync();
        Assert.True((await WithServiceAsync(s => s.CreateAsync(host.Id, Input(city.Id), true, Ct))).Succeeded);

        var second = await WithServiceAsync(s => s.CreateAsync(host.Id, Input(city.Id), true, Ct));

        Assert.Equal(ListingOutcome.AlreadyHasListing, second.Outcome);
        await using var db = factory.CreateDbContext();
        Assert.Equal(1, await db.Set<Listing>().CountAsync(l => l.HostId == host.Id, Ct));
    }

    [Fact]
    public async Task Create_WithoutAModerator_StillSucceeds()
    {
        TestEnvironment.RequireDatabase();
        await using (var db = factory.CreateDbContext())
        {
            await db.Set<Account>().Where(a => a.IsModerator).ExecuteUpdateAsync(u => u.SetProperty(a => a.IsModerator, false), Ct);
        }

        var host = await AuthTestSupport.AddAccountAsync(factory);
        var city = await ListingTestSupport.AddCityAsync(factory);
        var before = Outbox.Sent.Count;

        var result = await WithServiceAsync(s => s.CreateAsync(host.Id, Input(city.Id), true, Ct));

        Assert.True(result.Succeeded);
        Assert.Equal(before, Outbox.Sent.Count);
    }

    [Theory]
    [InlineData("approved")]
    [InlineData("paused")]
    public async Task Edit_OfTheCity_SendsAReviewedListingBackToPending(string status)
    {
        var (host, moderator, firstCity) = await ArrangeAsync();
        var other = await ListingTestSupport.AddCityAsync(factory);
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, firstCity.Id, l => l.Status = status));
        var before = Outbox.Sent.Count(m => SentTo(m, moderator));

        var result = await WithServiceAsync(s => s.UpdateAsync(host.Id, Input(other.Id), Ct));

        Assert.True(result.SentBackToPending);
        Assert.Equal(ListingStatuses.Pending, (await LoadAsync(host.Id)).Status);
        Assert.Equal(before + 1, Outbox.Sent.Count(m => SentTo(m, moderator)));
    }

    [Fact]
    public async Task Edit_OfTheHouseRules_SendsAnApprovedListingBackToPending()
    {
        var (host, moderator, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id, l => l.Status = ListingStatuses.Approved));
        var before = Outbox.Sent.Count(m => SentTo(m, moderator));

        var result = await WithServiceAsync(s => s.UpdateAsync(host.Id, Input(city.Id, i => i with { HouseRules = "No smoking." }), Ct));

        Assert.True(result.SentBackToPending);
        Assert.Equal(ListingStatuses.Pending, (await LoadAsync(host.Id)).Status);
        Assert.Equal(before + 1, Outbox.Sent.Count(m => SentTo(m, moderator)));
    }

    [Fact]
    public async Task Edit_OfOtherFields_AppliesAtOnce_AndKeepsTheStatus()
    {
        var (host, moderator, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id, l => l.Status = ListingStatuses.Approved));
        var before = Outbox.Sent.Count(m => SentTo(m, moderator));

        var result = await WithServiceAsync(s => s.UpdateAsync(
            host.Id, Input(city.Id, i => i with { MaxPeople = 4, MaxNights = 6, OffersTent = true, BikeSpace = false }), Ct));

        Assert.True(result.Succeeded);
        Assert.False(result.SentBackToPending);
        var listing = await LoadAsync(host.Id);
        Assert.Equal(ListingStatuses.Approved, listing.Status);
        Assert.Equal((short)4, listing.MaxPeople);
        Assert.Equal((short)6, listing.MaxNights);
        Assert.True(listing.OffersTent);
        Assert.False(listing.BikeSpace);
        Assert.Equal(before, Outbox.Sent.Count(m => SentTo(m, moderator)));
    }

    [Fact]
    public async Task Edit_OfARejectedListing_ResubmitsItAndClearsTheReason()
    {
        var (host, moderator, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(
            host.Id, city.Id, l => { l.Status = ListingStatuses.Rejected; l.RejectionReason = "Too vague."; }));
        var before = Outbox.Sent.Count(m => SentTo(m, moderator));

        var result = await WithServiceAsync(s => s.UpdateAsync(host.Id, Input(city.Id, i => i with { MaxNights = 4 }), Ct));

        Assert.True(result.SentBackToPending);
        var listing = await LoadAsync(host.Id);
        Assert.Equal(ListingStatuses.Pending, listing.Status);
        Assert.Null(listing.RejectionReason);
        Assert.Equal(before + 1, Outbox.Sent.Count(m => SentTo(m, moderator)));
    }

    [Fact]
    public async Task Edit_OfAPendingListing_StaysPending_AndSendsNoSecondE02()
    {
        var (host, moderator, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id));
        var before = Outbox.Sent.Count(m => SentTo(m, moderator));

        var result = await WithServiceAsync(s => s.UpdateAsync(host.Id, Input(city.Id, i => i with { HouseRules = "New rules." }), Ct));

        Assert.True(result.Succeeded);
        Assert.False(result.SentBackToPending);
        Assert.Equal(ListingStatuses.Pending, (await LoadAsync(host.Id)).Status);
        Assert.Equal(before, Outbox.Sent.Count(m => SentTo(m, moderator)));
    }

    [Fact]
    public async Task Edit_ToACityOfAClosedRegion_IsRefused()
    {
        var (host, _, city) = await ArrangeAsync();
        var closed = await ListingTestSupport.AddCityAsync(factory, regionOpen: false);
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id, l => l.Status = ListingStatuses.Approved));

        var result = await WithServiceAsync(s => s.UpdateAsync(host.Id, Input(closed.Id), Ct));

        Assert.Equal(ListingOutcome.Invalid, result.Outcome);
        var listing = await LoadAsync(host.Id);
        Assert.Equal(city.Id, listing.CityId);
        Assert.Equal(ListingStatuses.Approved, listing.Status);
    }

    [Fact]
    public async Task PauseAndResume_NeedNoReview()
    {
        var (host, moderator, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id, l => l.Status = ListingStatuses.Approved));
        var before = Outbox.Sent.Count(m => SentTo(m, moderator));

        Assert.True((await WithServiceAsync(s => s.PauseAsync(host.Id, Ct))).Succeeded);
        Assert.Equal(ListingStatuses.Paused, (await LoadAsync(host.Id)).Status);
        Assert.True((await WithServiceAsync(s => s.ResumeAsync(host.Id, Ct))).Succeeded);
        Assert.Equal(ListingStatuses.Approved, (await LoadAsync(host.Id)).Status);
        Assert.Equal(before, Outbox.Sent.Count(m => SentTo(m, moderator)));
    }

    [Fact]
    public async Task Pause_OfAPendingListing_IsNotAllowed()
    {
        var (host, _, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id));

        var result = await WithServiceAsync(s => s.PauseAsync(host.Id, Ct));

        Assert.Equal(ListingOutcome.NotAllowed, result.Outcome);
        Assert.Equal(ListingStatuses.Pending, (await LoadAsync(host.Id)).Status);
    }

    [Fact]
    public async Task Delete_RemovesTheListing_AndKeepsTheAccount()
    {
        var (host, _, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id));

        Assert.True(await WithServiceAsync(s => s.DeleteAsync(host.Id, Ct)));

        await using var db = factory.CreateDbContext();
        Assert.False(await db.Set<Listing>().AnyAsync(l => l.HostId == host.Id, Ct));
        Assert.True(await db.Set<Account>().AnyAsync(a => a.Id == host.Id, Ct));
    }

    [Fact]
    public async Task NewPage_NeedsASession_RendersUntickedConsent_AndCreatesTheListing()
    {
        var (host, _, city) = await ArrangeAsync();
        using var anonymous = factory.CreateFormClient();
        using var denied = await anonymous.GetAsync("/es/listing/new/", Ct);
        Assert.Equal(HttpStatusCode.Redirect, denied.StatusCode);
        Assert.StartsWith("/es/signin/", denied.Headers.Location!.OriginalString, StringComparison.Ordinal);

        using var client = factory.CreateFormClient();
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, host, SignInKinds.EmailLink);
        Assert.NotNull(AuthTestSupport.SessionCookie(signIn));
        using var form = await client.GetAsync("/es/listing/new/", Ct);
        Assert.Equal(HttpStatusCode.OK, form.StatusCode);
        var html = await form.Content.ReadAsStringAsync(Ct);
        Assert.Contains($"value=\"{city.Id}\"", html, StringComparison.Ordinal);
        Assert.Contains("name=\"Consent\" value=\"true\" />", html, StringComparison.Ordinal);
        Assert.DoesNotContain("name=\"Consent\" value=\"true\" checked", html, StringComparison.Ordinal);

        List<KeyValuePair<string, string>> Fields(bool consent)
        {
            var fields = new List<KeyValuePair<string, string>>
            {
                new("CityId", city.Id.ToString(System.Globalization.CultureInfo.InvariantCulture)),
                new("OffersSofa", "true"),
                new("MaxPeople", "2"),
                new("MaxNights", "3"),
                new("HouseRules", "Quiet after ten."),
            };
            if (consent)
            {
                fields.Add(new("Consent", "true"));
            }

            return fields;
        }

        using var refused = await client.PostFormAsync("/es/listing/new/", Fields(false), null, Ct);
        Assert.Equal(HttpStatusCode.OK, refused.StatusCode);
        Assert.Contains("role=\"alert\"", await refused.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        await using (var db = factory.CreateDbContext())
        {
            Assert.False(await db.Set<Listing>().AnyAsync(l => l.HostId == host.Id, Ct));
        }

        using var created = await client.PostFormAsync("/es/listing/new/", Fields(true), null, Ct);
        Assert.Equal(HttpStatusCode.Redirect, created.StatusCode);
        Assert.Equal("/es/account/", created.Headers.Location!.OriginalString);
        Assert.Equal(ListingStatuses.Pending, (await LoadAsync(host.Id)).Status);
    }

    [Fact]
    public async Task AccountPage_ShowsTheListing_AndTheOwnerCanDeleteItAfterConfirming()
    {
        var (host, _, city) = await ArrangeAsync();
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(
            host.Id, city.Id, l => { l.Status = ListingStatuses.Rejected; l.RejectionReason = "Add more detail."; }));
        using var client = factory.CreateFormClient();
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, host, SignInKinds.EmailLink);
        Assert.NotNull(AuthTestSupport.SessionCookie(signIn));

        using var account = await client.GetAsync("/es/account/", Ct);
        var html = await account.Content.ReadAsStringAsync(Ct);
        Assert.Contains("Add more detail.", html, StringComparison.Ordinal);
        Assert.Contains("/es/listing/delete/", html, StringComparison.Ordinal);

        using var confirm = await client.GetAsync("/es/listing/delete/", Ct);
        Assert.Equal(HttpStatusCode.OK, confirm.StatusCode);
        await using (var db = factory.CreateDbContext())
        {
            Assert.True(await db.Set<Listing>().AnyAsync(l => l.HostId == host.Id, Ct));
        }

        using var deleted = await client.PostFormAsync("/es/listing/delete/", [], null, Ct);
        Assert.Equal(HttpStatusCode.Redirect, deleted.StatusCode);
        await using var check = factory.CreateDbContext();
        Assert.False(await check.Set<Listing>().AnyAsync(l => l.HostId == host.Id, Ct));
        Assert.True(await check.Set<Account>().AnyAsync(a => a.Id == host.Id, Ct));
    }
}
