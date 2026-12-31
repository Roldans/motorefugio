using System.Net;
using System.Text.RegularExpressions;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Accounts;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;
using MotoRefugio.Web.Requests;
using Xunit;

namespace MotoRefugio.IntegrationTests.Constitution;

// C17 (FR-004, FR-026): while the moderator's switch is closed nobody new becomes a traveller, by any route, whatever the
// form shows; hosts can still sign up and existing travellers keep sending requests.
[Trait("Category", "Constitution")]
public partial class TravellerSwitchTests(LenientSignInFactory factory) : IClassFixture<LenientSignInFactory>
{
    private const string SignupUrl = "/es/signup/";
    private const string BecomeUrl = "/es/account/become-traveller/";

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private DateOnly Today => factory.Time.TodayInMadrid();

    private async Task ArrangeAsync(bool open)
    {
        TestEnvironment.RequireDatabase();
        await RequestTestSupport.SetSwitchAsync(factory, open);
    }

    private string Pending(string email) => factory.Services.GetRequiredService<PendingSignup>().Protect(email);

    private static string FormUrl(string pending) => SignupUrl + "?p=" + Uri.EscapeDataString(pending);

    private static List<KeyValuePair<string, string>> SignupFields(string pending, string role, string? bike)
    {
        var fields = new List<KeyValuePair<string, string>>
        {
            new("p", pending),
            new("Pseudonym", Synthetic.Pseudonym()),
            new("InterfaceLanguage", "es"),
            new("Languages", "es"),
            new("Over18", "true"),
            new("AcceptPrivacy", "true"),
            new("AcceptTerms", "true"),
            new("Role", role),
        };
        if (bike is not null)
        {
            fields.Add(new("Bike", bike));
        }

        return fields;
    }

    private async Task<Account?> AccountByEmailAsync(string email)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<Account>().AsNoTracking().SingleOrDefaultAsync(a => a.Email == email, Ct);
    }

    private async Task<HttpResponseMessage> SignUpAsync(string email, string role, string? bike)
    {
        using var client = factory.CreateFormClient();
        var pending = Pending(email);
        return await client.PostFormAsync(FormUrl(pending), SignupFields(pending, role, bike), SignupUrl, Ct);
    }

    private async Task<string> SignupFormAsync()
    {
        using var client = factory.CreateFormClient();
        using var response = await client.GetAsync(FormUrl(Pending(Synthetic.Email())), Ct);
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        return await response.Content.ReadAsStringAsync(Ct);
    }

    [Fact]
    public async Task WhileClosed_TheSignupForm_OffersOnlyTheHostRole()
    {
        await ArrangeAsync(open: false);

        var html = await SignupFormAsync();

        Assert.Contains("value=\"host\"", html, StringComparison.Ordinal);
        Assert.DoesNotContain("value=\"traveller\"", html, StringComparison.Ordinal);
        Assert.DoesNotContain("name=\"Bike\"", html, StringComparison.Ordinal);
    }

    [Fact]
    public async Task WhenOpen_TheSignupForm_OffersTheTravellerRoleAndTheBike_WithHostAsTheDefault()
    {
        await ArrangeAsync(open: true);

        var html = await SignupFormAsync();

        Assert.Matches(HostChecked(), html);
        Assert.Contains("value=\"traveller\"", html, StringComparison.Ordinal);
        Assert.Contains("name=\"Bike\"", html, StringComparison.Ordinal);
    }

    [Fact]
    public async Task WhileClosed_ATravellerSignup_IsRefused_AndCreatesNoAccountAndNoSession()
    {
        await ArrangeAsync(open: false);
        var email = Synthetic.Email();
        var sessions = (await AuthTestSupport.SessionsAsync(factory)).Count;

        using var response = await SignUpAsync(email, "traveller", RequestTestSupport.Bike());

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Contains("registro de viajeros est", await response.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        Assert.Null(await AccountByEmailAsync(email));
        Assert.Null(AuthTestSupport.SessionCookie(response));
        Assert.Equal(sessions, (await AuthTestSupport.SessionsAsync(factory)).Count);
    }

    [Fact]
    public async Task WhileClosed_AHostSignup_StillWorks_AndHostRoleIsTheOnlyRoleGranted()
    {
        await ArrangeAsync(open: false);
        var email = Synthetic.Email();

        using var response = await SignUpAsync(email, "host", RequestTestSupport.Bike());

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        var account = await AccountByEmailAsync(email);
        Assert.NotNull(account);
        Assert.False(account.IsTraveller);
        Assert.Null(account.Bike);
    }

    [Fact]
    public async Task WhenOpen_ATravellerSignup_CreatesATravellerWithTheBike()
    {
        await ArrangeAsync(open: true);
        var email = Synthetic.Email();
        var bike = RequestTestSupport.Bike();

        using var response = await SignUpAsync(email, "traveller", bike);

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        var account = await AccountByEmailAsync(email);
        Assert.NotNull(account);
        Assert.True(account.IsTraveller);
        Assert.Equal(bike, account.Bike);
    }

    [Theory]
    [InlineData(null)]
    [InlineData("   ")]
    [InlineData("tooLong")]
    public async Task WhenOpen_ATravellerSignupWithoutAValidBike_IsRefused_AndCreatesNoAccount(string? bike)
    {
        await ArrangeAsync(open: true);
        var email = Synthetic.Email();

        using var response = await SignUpAsync(email, "traveller", bike == "tooLong" ? new string('b', AccountRules.MaxBikeLength + 1) : bike);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Contains("role=\"alert\"", await response.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        Assert.Null(await AccountByEmailAsync(email));
    }

    [Fact]
    public async Task WhileClosed_BecomeTraveller_ShowsTheClosedMessageAndNoForm()
    {
        await ArrangeAsync(open: false);
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var client = await RequestTestSupport.SignedInClientAsync(factory, account);

        using var response = await client.GetAsync(BecomeUrl, Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var html = await response.Content.ReadAsStringAsync(Ct);
        Assert.Contains("registro de viajeros est", html, StringComparison.Ordinal);
        Assert.DoesNotContain("name=\"Bike\"", html, StringComparison.Ordinal);
    }

    [Fact]
    public async Task WhileClosed_ABecomeTravellerPost_EvenHandCrafted_IsRefusedOnTheServer()
    {
        await ArrangeAsync(open: false);
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var client = await RequestTestSupport.SignedInClientAsync(factory, account);

        using var response = await client.PostFormAsync(
            RequestTestSupport.TokenPage, [new("Bike", RequestTestSupport.Bike()), new("IsTraveller", "true")], BecomeUrl, Ct);

        Assert.Equal(HttpStatusCode.Forbidden, response.StatusCode);
        var after = await AuthTestSupport.ReloadAsync(factory, account.Id);
        Assert.False(after.IsTraveller);
        Assert.Null(after.Bike);
    }

    [Fact]
    public async Task WhileClosed_TheService_RefusesBecomeTraveller_AndChangesNothing()
    {
        await ArrangeAsync(open: false);
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var scope = factory.Services.CreateScope();

        var result = await scope.ServiceProvider.GetRequiredService<TravellerService>()
            .BecomeTravellerAsync(account.Id, RequestTestSupport.Bike(), Ct);

        Assert.Equal(TravellerOutcome.SwitchClosed, result.Outcome);
        Assert.False((await AuthTestSupport.ReloadAsync(factory, account.Id)).IsTraveller);
    }

    [Fact]
    public async Task WhenOpen_BecomeTraveller_AddsTheBike_AndASecondCallChangesNothing()
    {
        await ArrangeAsync(open: true);
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var client = await RequestTestSupport.SignedInClientAsync(factory, account);
        var bike = RequestTestSupport.Bike();

        using var first = await client.PostFormAsync(RequestTestSupport.TokenPage, [new("Bike", bike)], BecomeUrl, Ct);
        using var second = await client.PostFormAsync(RequestTestSupport.TokenPage, [new("Bike", "Another Synthetic Bike")], BecomeUrl, Ct);

        Assert.Equal(HttpStatusCode.Redirect, first.StatusCode);
        Assert.Equal(HttpStatusCode.Redirect, second.StatusCode);
        var after = await AuthTestSupport.ReloadAsync(factory, account.Id);
        Assert.True(after.IsTraveller);
        Assert.Equal(bike, after.Bike);
    }

    [Fact]
    public async Task AnExistingTraveller_BecomingATravellerAgain_IsIdempotent_EvenWhileClosed()
    {
        await ArrangeAsync(open: false);
        var traveller = await RequestTestSupport.AddTravellerAsync(factory);
        using var scope = factory.Services.CreateScope();

        var result = await scope.ServiceProvider.GetRequiredService<TravellerService>()
            .BecomeTravellerAsync(traveller.Id, "Another Synthetic Bike", Ct);

        Assert.Equal(TravellerOutcome.AlreadyTraveller, result.Outcome);
        Assert.Equal(traveller.Bike, (await AuthTestSupport.ReloadAsync(factory, traveller.Id)).Bike);
    }

    [Theory]
    [InlineData("")]
    [InlineData("tooLong")]
    [InlineData("bad\u0007bike")]
    public async Task WhenOpen_BecomeTravellerWithAnInvalidBike_IsRefused_AndChangesNothing(string bike)
    {
        await ArrangeAsync(open: true);
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var scope = factory.Services.CreateScope();

        var result = await scope.ServiceProvider.GetRequiredService<TravellerService>()
            .BecomeTravellerAsync(account.Id, bike == "tooLong" ? new string('b', AccountRules.MaxBikeLength + 1) : bike, Ct);

        Assert.Equal(TravellerOutcome.Invalid, result.Outcome);
        Assert.False((await AuthTestSupport.ReloadAsync(factory, account.Id)).IsTraveller);
    }

    [Fact]
    public async Task ClosingTheSwitch_DoesNotStopAnExistingTravellerSendingARequest_ByFormOrService()
    {
        await ArrangeAsync(open: false);
        var traveller = await RequestTestSupport.AddTravellerAsync(factory);
        var (_, listing) = await RequestTestSupport.AddApprovedListingAsync(factory);
        using var client = await RequestTestSupport.SignedInClientAsync(factory, traveller);

        using var byForm = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(Today.AddDays(5), Today.AddDays(7)));
        using var scope = factory.Services.CreateScope();
        var byService = await scope.ServiceProvider.GetRequiredService<RequestService>().SendAsync(
            traveller.Id, listing.Id, new RequestInput(Today.AddDays(20), Today.AddDays(22), 1), "Second request.", Ct);

        Assert.Equal(HttpStatusCode.Redirect, byForm.StatusCode);
        Assert.Equal(RequestOutcome.Sent, byService.Outcome);
        Assert.Equal(2, (await RequestTestSupport.RequestsOfAsync(factory, traveller.Id)).Count);
    }

    [Fact]
    public async Task ASwitchClosedBetweenTheFormAndThePost_IsHonoured()
    {
        await ArrangeAsync(open: true);
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var client = await RequestTestSupport.SignedInClientAsync(factory, account);
        using var form = await client.GetAsync(BecomeUrl, Ct);
        Assert.Contains("name=\"Bike\"", await form.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        await RequestTestSupport.SetSwitchAsync(factory, false);

        using var post = await client.PostFormAsync(RequestTestSupport.TokenPage, [new("Bike", RequestTestSupport.Bike())], BecomeUrl, Ct);

        Assert.Equal(HttpStatusCode.Forbidden, post.StatusCode);
        Assert.False((await AuthTestSupport.ReloadAsync(factory, account.Id)).IsTraveller);
    }

    [GeneratedRegex("<input[^>]*value=\"host\"[^>]*checked", RegexOptions.CultureInvariant, matchTimeoutMilliseconds: 2000)]
    private static partial Regex HostChecked();
}
