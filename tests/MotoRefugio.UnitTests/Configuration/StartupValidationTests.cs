using System.Security.Cryptography;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Options;
using MotoRefugio.Web.Configuration;
using Xunit;

namespace MotoRefugio.UnitTests.Configuration;

public class StartupValidationTests
{
    private static IHost Build(string env, Dictionary<string, string?> settings)
    {
        var builder = Host.CreateApplicationBuilder(new HostApplicationBuilderSettings
        {
            EnvironmentName = env,
            DisableDefaults = true,
        });
        builder.Configuration.AddInMemoryCollection(settings);
        builder.Services.AddAppOptions(builder.Configuration);
        return builder.Build();
    }

    private static Dictionary<string, string?> Production() => new()
    {
        ["ConnectionStrings:Main"] = "Host=db;Database=x;Username=u;Passfile=/not/a/real/file",
        ["Security:AbuseKey"] = Convert.ToHexString(RandomNumberGenerator.GetBytes(24)),
        ["Email:Sink"] = "Console",
    };

    [Fact]
    public async Task Production_WithoutProofDays_RefusesToStart()
    {
        using var host = Build("Production", Production());
        var ex = await Assert.ThrowsAsync<OptionsValidationException>(
            () => host.StartAsync(TestContext.Current.CancellationToken));
        Assert.Contains(ex.Failures, f => f.Contains("Retention:ProofDays"));
    }

    [Fact]
    public async Task Production_WithUnparsableProofDays_FailsByKeyOnly()
    {
        var settings = Production();
        settings["Retention:ProofDays"] = "abcSENTINEL";
        using var host = Build("Production", settings);
        var ex = await Assert.ThrowsAsync<OptionsValidationException>(
            () => host.StartAsync(TestContext.Current.CancellationToken));
        Assert.Contains(ex.Failures, f => f.Contains("Retention:ProofDays"));
        Assert.DoesNotContain(ex.Failures, f => f.Contains("SENTINEL"));
        for (Exception? e = ex; e is not null; e = e.InnerException)
        {
            Assert.DoesNotContain("SENTINEL", e.Message);
        }
    }

    [Fact]
    public async Task Production_WithProofDays_Starts()
    {
        var settings = Production();
        settings["Retention:ProofDays"] = "30";
        using var host = Build("Production", settings);
        await host.StartAsync(TestContext.Current.CancellationToken);
        await host.StopAsync(TestContext.Current.CancellationToken);
    }

    [Fact]
    public async Task Development_WithoutSettings_Starts()
    {
        using var host = Build("Development", []);
        await host.StartAsync(TestContext.Current.CancellationToken);
        await host.StopAsync(TestContext.Current.CancellationToken);
    }
}
