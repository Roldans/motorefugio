using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.DependencyInjection;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Jobs;
using Xunit;

namespace MotoRefugio.IntegrationTests.Jobs;

public sealed class RetentionGateFactory : AppFactory
{
    protected override void ConfigureWebHost(IWebHostBuilder builder)
    {
        base.ConfigureWebHost(builder);
        builder.UseSetting("Jobs:Enabled", "true");
        builder.UseSetting("Jobs:RetentionMinutes", "1440");
    }
}

// T038: the retention job runs once before the host serves requests, then on a timer.
public class RetentionStartupGateTests(RetentionGateFactory factory) : IClassFixture<RetentionGateFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    [Fact]
    public async Task Startup_RunsTheJobOnceThenTheTimerRunsItAgain()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var past = factory.Time.GetUtcNow() - TimeSpan.FromDays(1);
        var atStartup = await RetentionTestSupport.AddSessionAsync(factory, account, past);

        _ = factory.Services;

        Assert.False(await RetentionTestSupport.ExistsSessionAsync(factory, atStartup));
        var lease = await RetentionTestSupport.LeaseAsync(factory, JobNames.Retention);
        Assert.NotNull(lease?.LastCompletedAt);

        var later = await RetentionTestSupport.AddSessionAsync(factory, account, factory.Time.GetUtcNow());
        factory.Time.Advance(TimeSpan.FromMinutes(1439));
        Assert.True(await RetentionTestSupport.ExistsSessionAsync(factory, later));

        factory.Time.Advance(TimeSpan.FromMinutes(1));
        await WaitUntilAsync(async () => !await RetentionTestSupport.ExistsSessionAsync(factory, later));
    }

    private static async Task WaitUntilAsync(Func<Task<bool>> condition)
    {
        for (var i = 0; i < 600; i++)
        {
            if (await condition())
            {
                return;
            }

            await Task.Delay(100, Ct);
        }

        Assert.Fail("The hosted retention job did not run after the interval.");
    }
}

public class RetentionJobsDisabledTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    [Fact]
    public async Task WithJobsDisabled_NeitherStartupNorTimeDeletesAnything()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var expired = await RetentionTestSupport.AddSessionAsync(factory, account, factory.Time.GetUtcNow() - TimeSpan.FromDays(1));

        _ = factory.Services;
        factory.Time.Advance(TimeSpan.FromMinutes(600));

        Assert.True(await RetentionTestSupport.ExistsSessionAsync(factory, expired));
    }
}
