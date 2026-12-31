using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.IntegrationTests.Jobs;
using Xunit;

namespace MotoRefugio.IntegrationTests.Constitution;

// T039, Principle VII: the server/anti-abuse log (abuse entries and email failures) is kept 30 days, no longer.
[Trait("Category", "Constitution")]
public class RetentionLogsTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static readonly TimeSpan Limit = TimeSpan.FromDays(30);

    [Fact]
    public async Task AbuseLog_IsPurgedAtExactlyThirtyDaysAndKeptJustBefore()
    {
        TestEnvironment.RequireDatabase();
        var now = factory.Time.GetUtcNow();
        var atLimit = await RetentionTestSupport.AddAbuseEntryAsync(factory, now - Limit);
        var justInside = await RetentionTestSupport.AddAbuseEntryAsync(factory, now - Limit + TimeSpan.FromMinutes(1));

        for (var run = 0; run < 2; run++)
        {
            Assert.True((await RetentionTestSupport.RunAsync(factory)).Acquired);
            Assert.False(await RetentionTestSupport.ExistsAbuseAsync(factory, atLimit));
            Assert.True(await RetentionTestSupport.ExistsAbuseAsync(factory, justInside));
        }
    }

    [Fact]
    public async Task EmailFailure_IsPurgedAtExactlyThirtyDaysAndKeptJustBefore()
    {
        TestEnvironment.RequireDatabase();
        var now = factory.Time.GetUtcNow();
        var atLimit = await RetentionTestSupport.AddEmailFailureAsync(factory, now - Limit);
        var justInside = await RetentionTestSupport.AddEmailFailureAsync(factory, now - Limit + TimeSpan.FromMinutes(1));

        for (var run = 0; run < 2; run++)
        {
            await RetentionTestSupport.RunAsync(factory);
            Assert.False(await RetentionTestSupport.ExistsFailureAsync(factory, atLimit));
            Assert.True(await RetentionTestSupport.ExistsFailureAsync(factory, justInside));
        }
    }

    [Fact]
    public async Task ARunAfterALongSleep_CatchesUpOnEverythingPastTheLimit()
    {
        TestEnvironment.RequireDatabase();
        var now = factory.Time.GetUtcNow();
        var abuse = await RetentionTestSupport.AddAbuseEntryAsync(factory, now - TimeSpan.FromDays(5));
        var failure = await RetentionTestSupport.AddEmailFailureAsync(factory, now - TimeSpan.FromDays(20));

        factory.Time.Advance(TimeSpan.FromDays(40));
        await RetentionTestSupport.RunAsync(factory);

        Assert.False(await RetentionTestSupport.ExistsAbuseAsync(factory, abuse));
        Assert.False(await RetentionTestSupport.ExistsFailureAsync(factory, failure));
    }
}
