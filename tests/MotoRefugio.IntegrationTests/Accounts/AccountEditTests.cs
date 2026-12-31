using System.Net;
using MotoRefugio.IntegrationTests.Infrastructure;
using Xunit;

namespace MotoRefugio.IntegrationTests.Accounts;

public class AccountEditTests(LenientSignInFactory factory) : IClassFixture<LenientSignInFactory>
{
    private const string OldBike = "Synthetic Tourer 650";

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private async Task<(FormClient Client, MotoRefugio.Web.Data.Entities.Account Account)> SignedInAsync(bool traveller)
    {
        TestEnvironment.RequireDatabase();
        var client = factory.CreateFormClient();
        var account = await AuthTestSupport.AddAccountAsync(factory, b =>
        {
            if (traveller)
            {
                b.AsTraveller().WithBike(OldBike);
            }
        });
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, account);
        Assert.Equal(HttpStatusCode.Redirect, signIn.StatusCode);
        return (client, account);
    }

    private static List<KeyValuePair<string, string>> Form(MotoRefugio.Web.Data.Entities.Account account, string? bike)
    {
        var form = new List<KeyValuePair<string, string>>
        {
            new("Pseudonym", account.Pseudonym),
            new("Languages", "es"),
            new("InterfaceLanguage", "es"),
        };
        if (bike is not null)
        {
            form.Add(new("Bike", bike));
        }

        return form;
    }

    private async Task<HttpResponseMessage> PostAsync(FormClient client, MotoRefugio.Web.Data.Entities.Account account, string? bike)
        => await client.PostFormAsync("/es/account/edit/", Form(account, bike), "/es/account/edit/", Ct);

    private async Task AssertRefusedAsync(string? bike)
    {
        var (client, account) = await SignedInAsync(true);
        using (client)
        {
            using var post = await PostAsync(client, account, bike);
            Assert.Equal(HttpStatusCode.OK, post.StatusCode);
            Assert.Contains("role=\"alert\"", await post.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
            Assert.Equal(OldBike, (await AuthTestSupport.ReloadAsync(factory, account.Id)).Bike);
        }
    }

    [Fact]
    public async Task Traveller_EditSavesTheBike()
    {
        var (client, account) = await SignedInAsync(true);
        using (client)
        {
            using var get = await client.GetAsync("/es/account/edit/", Ct);
            Assert.Contains(OldBike, await get.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);

            using var post = await PostAsync(client, account, "  Synthetic Roadster 900  ");
            Assert.Equal(HttpStatusCode.Redirect, post.StatusCode);
            Assert.Equal("Synthetic Roadster 900", (await AuthTestSupport.ReloadAsync(factory, account.Id)).Bike);
        }
    }

    [Fact]
    public Task Traveller_EmptyBike_IsRefused_AndNothingChanges() => AssertRefusedAsync(string.Empty);

    [Fact]
    public Task Traveller_WhitespaceBike_IsRefused() => AssertRefusedAsync("   ");

    [Fact]
    public Task Traveller_BikeOver80Characters_IsRefused() => AssertRefusedAsync(new string('b', 81));

    [Fact]
    public async Task Traveller_BikeOf80Characters_IsSaved()
    {
        var (client, account) = await SignedInAsync(true);
        using (client)
        {
            var bike = new string('b', 80);
            using var post = await PostAsync(client, account, bike);
            Assert.Equal(HttpStatusCode.Redirect, post.StatusCode);
            Assert.Equal(bike, (await AuthTestSupport.ReloadAsync(factory, account.Id)).Bike);
        }
    }

    [Fact]
    public async Task HostOnly_EditPage_HasNoBikeField()
    {
        var (client, _) = await SignedInAsync(false);
        using (client)
        {
            using var get = await client.GetAsync("/es/account/edit/", Ct);
            Assert.Equal(HttpStatusCode.OK, get.StatusCode);
            Assert.DoesNotContain("name=\"Bike\"", await get.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        }
    }

    [Fact]
    public async Task HostOnly_PostedBike_IsIgnored()
    {
        var (client, account) = await SignedInAsync(false);
        using (client)
        {
            using var post = await PostAsync(client, account, "Synthetic Cruiser 1200");
            Assert.Equal(HttpStatusCode.Redirect, post.StatusCode);
            Assert.Null((await AuthTestSupport.ReloadAsync(factory, account.Id)).Bike);
        }
    }
}
