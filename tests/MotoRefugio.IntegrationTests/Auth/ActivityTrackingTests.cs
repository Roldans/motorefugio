using System.Net;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;
using Xunit;

namespace MotoRefugio.IntegrationTests.Auth;

public class ActivityTrackingTests(LenientSignInFactory factory) : IClassFixture<LenientSignInFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private static readonly DateOnly Stale = new(2026, 11, 1);

    private async Task<(FormClient Client, Account Account)> SignedInStaleAsync()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory, b => b.WithLastActivityOn(Stale));
        var client = factory.CreateFormClient();
        using var response = await AuthTestSupport.SignInAsync(factory, client, account);
        await using var db = factory.CreateDbContext();
        await db.Set<Account>().Where(a => a.Id == account.Id).ExecuteUpdateAsync(
            set => set.SetProperty(a => a.LastActivityOn, Stale).SetProperty(a => a.InactivityWarnedOn, new DateOnly(2026, 12, 1)),
            Ct);
        return (client, account);
    }

    private static Task<HttpResponseMessage> PostSignIn(FormClient client)
        => client.PostFormAsync("/es/signin/", [new("Email", Synthetic.Email()), new("Next", string.Empty)], null, Ct);

    [Fact]
    public async Task SignedInPost_SetsTodayAndClearsTheInactivityWarning()
    {
        var (client, account) = await SignedInStaleAsync();
        using var _ = client;

        using var response = await PostSignIn(client);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var reloaded = await AuthTestSupport.ReloadAsync(factory, account.Id);
        Assert.Equal(factory.Time.TodayInMadrid(), reloaded.LastActivityOn);
        Assert.Null(reloaded.InactivityWarnedOn);
    }

    [Fact]
    public async Task SignedInGet_IsNotActivity()
    {
        var (client, account) = await SignedInStaleAsync();
        using var _ = client;

        using var response = await client.GetAsync("/es/", Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var reloaded = await AuthTestSupport.ReloadAsync(factory, account.Id);
        Assert.Equal(Stale, reloaded.LastActivityOn);
        Assert.NotNull(reloaded.InactivityWarnedOn);
    }

    [Fact]
    public async Task AnonymousPost_TouchesNoAccount()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory, b => b.WithLastActivityOn(Stale));
        using var client = factory.CreateFormClient();

        using var response = await PostSignIn(client);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(Stale, (await AuthTestSupport.ReloadAsync(factory, account.Id)).LastActivityOn);
    }

    [Fact]
    public async Task Tracker_WritesOnlyWhenSomethingChanges()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory, b => b.WithLastActivityOn(Stale));
        using var scope = factory.Services.CreateScope();
        var tracker = scope.ServiceProvider.GetRequiredService<ActivityTracker>();

        Assert.True(await tracker.RecordAsync(account.Id, Ct));
        Assert.False(await tracker.RecordAsync(account.Id, Ct));
        Assert.Equal(factory.Time.TodayInMadrid(), (await AuthTestSupport.ReloadAsync(factory, account.Id)).LastActivityOn);
    }
}
