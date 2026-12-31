using Microsoft.Extensions.Configuration;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Cli;
using Xunit;

namespace MotoRefugio.IntegrationTests.Cli;

public class SetModeratorTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private (int Code, string Out, string Err) Run(string email)
    {
        var config = new ConfigurationBuilder()
            .AddInMemoryCollection(new Dictionary<string, string?> { ["ConnectionStrings:Main"] = factory.Database.ConnectionString })
            .Build();
        using var stdout = new StringWriter();
        using var stderr = new StringWriter();
        var code = SetModerator.RunVerb(email, config, stdout, stderr);
        return (code, stdout.ToString(), stderr.ToString());
    }

    [Fact]
    public async Task AMixedCaseAddressWithSpaces_SetsOnlyThatAccount()
    {
        TestEnvironment.RequireDatabase();
        var target = await AuthTestSupport.AddAccountAsync(factory);
        var other = await AuthTestSupport.AddAccountAsync(factory);
        var existing = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator());

        var r = Run("  " + target.Email.ToUpperInvariant() + " ");

        Assert.Equal(CommandRunner.Ok, r.Code);
        Assert.DoesNotContain(target.Email, r.Out + r.Err, StringComparison.OrdinalIgnoreCase);
        Assert.True((await AuthTestSupport.ReloadAsync(factory, target.Id)).IsModerator);
        Assert.False((await AuthTestSupport.ReloadAsync(factory, other.Id)).IsModerator);
        Assert.True((await AuthTestSupport.ReloadAsync(factory, existing.Id)).IsModerator);
    }

    [Fact]
    public async Task AnUnknownAddress_ExitsFiveWithoutEchoOrChange()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var unknown = Synthetic.Email();

        var r = Run(unknown);

        Assert.Equal(CommandRunner.AccountNotFound, r.Code);
        Assert.DoesNotContain(unknown, r.Out + r.Err, StringComparison.OrdinalIgnoreCase);
        Assert.False((await AuthTestSupport.ReloadAsync(factory, account.Id)).IsModerator);
    }
}
