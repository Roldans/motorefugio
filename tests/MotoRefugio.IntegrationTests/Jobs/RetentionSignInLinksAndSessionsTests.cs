using MotoRefugio.IntegrationTests.Infrastructure;
using Xunit;

namespace MotoRefugio.IntegrationTests.Jobs;

// T039: retention rules 8 (sign-in links) and 9 (sessions) at their exact boundaries.
public class RetentionSignInLinksAndSessionsTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static readonly TimeSpan Day = TimeSpan.FromDays(1);
    private static readonly TimeSpan Minute = TimeSpan.FromMinutes(1);

    [Fact]
    public async Task Rule8_DeletesLinksOneDayAfterExpiryAndKeepsTheRest()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var now = factory.Time.GetUtcNow();
        var expiredAtLimit = await RetentionTestSupport.AddLinkAsync(factory, account, now - Day);
        var expiredInside = await RetentionTestSupport.AddLinkAsync(factory, account, now - Day + Minute);
        var usedAtLimit = await RetentionTestSupport.AddLinkAsync(factory, account, now + Day, now - Day);
        var usedInside = await RetentionTestSupport.AddLinkAsync(factory, account, now + Day, now - Day + Minute);
        var usedRecently = await RetentionTestSupport.AddLinkAsync(factory, account, now + Day, now - Minute);

        for (var run = 0; run < 2; run++)
        {
            await RetentionTestSupport.RunAsync(factory);
            Assert.False(await RetentionTestSupport.ExistsLinkAsync(factory, expiredAtLimit));
            Assert.True(await RetentionTestSupport.ExistsLinkAsync(factory, expiredInside));
            Assert.False(await RetentionTestSupport.ExistsLinkAsync(factory, usedAtLimit));
            Assert.True(await RetentionTestSupport.ExistsLinkAsync(factory, usedInside));
            Assert.True(await RetentionTestSupport.ExistsLinkAsync(factory, usedRecently));
        }
    }

    [Fact]
    public async Task Rule9_DeletesSessionsExpiredAtNowAndKeepsLiveOnes()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var now = factory.Time.GetUtcNow();
        var expiredNow = await RetentionTestSupport.AddSessionAsync(factory, account, now);
        var expiredEarlier = await RetentionTestSupport.AddSessionAsync(factory, account, now - Day);
        var live = await RetentionTestSupport.AddSessionAsync(factory, account, now + Minute);

        for (var run = 0; run < 2; run++)
        {
            await RetentionTestSupport.RunAsync(factory);
            Assert.False(await RetentionTestSupport.ExistsSessionAsync(factory, expiredNow));
            Assert.False(await RetentionTestSupport.ExistsSessionAsync(factory, expiredEarlier));
            Assert.True(await RetentionTestSupport.ExistsSessionAsync(factory, live));
        }
    }
}
