using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Options;
using Microsoft.Extensions.Time.Testing;
using MotoRefugio.Web.Configuration;
using MotoRefugio.Web.Jobs;
using Xunit;

namespace MotoRefugio.UnitTests.Jobs;

public class RetentionHostedServiceTests
{
    private static async Task WaitForAsync(Func<bool> condition)
    {
        for (var i = 0; i < 1000 && !condition(); i++)
        {
            await Task.Delay(10, TestContext.Current.CancellationToken);
        }

        Assert.True(condition());
    }

    private sealed class FakeJob(Func<int, Exception?> failure) : IRetentionJob
    {
        private int _runs;

        public int Runs => Volatile.Read(ref _runs);

        public Task<RetentionRunResult> RunOnceAsync(CancellationToken ct)
        {
            var run = Interlocked.Increment(ref _runs);
            if (failure(run) is { } ex)
            {
                throw ex;
            }

            return Task.FromResult(new RetentionRunResult(true, new Dictionary<int, int>(), false));
        }
    }

    private static RetentionHostedService Build(FakeJob job, bool enabled, int minutes, FakeTimeProvider time)
    {
        var services = new ServiceCollection();
        services.AddSingleton<IRetentionJob>(job);
        var provider = services.BuildServiceProvider();
        var options = Options.Create(new JobsOptions { Enabled = enabled, RetentionMinutes = minutes });
        return new RetentionHostedService(
            provider.GetRequiredService<IServiceScopeFactory>(), options, time, NullLogger<RetentionHostedService>.Instance);
    }

    [Fact]
    public async Task Disabled_NeverRuns()
    {
        var time = new FakeTimeProvider();
        var job = new FakeJob(_ => null);
        var service = Build(job, enabled: false, minutes: 2, time);

        await service.StartAsync(TestContext.Current.CancellationToken);
        time.Advance(TimeSpan.FromMinutes(10));
        await service.StopAsync(TestContext.Current.CancellationToken);

        Assert.Equal(0, job.Runs);
    }

    [Fact]
    public async Task Enabled_RunsOncePerIntervalAndNotAtStart()
    {
        var time = new FakeTimeProvider();
        var job = new FakeJob(_ => null);
        var service = Build(job, enabled: true, minutes: 2, time);

        await service.StartAsync(TestContext.Current.CancellationToken);
        Assert.Equal(0, job.Runs);
        time.Advance(TimeSpan.FromMinutes(2));
        await WaitForAsync(() => job.Runs == 1);
        await service.StopAsync(TestContext.Current.CancellationToken);

        Assert.Equal(1, job.Runs);
    }

    [Fact]
    public async Task AJobException_DoesNotKillTheLoop()
    {
        var time = new FakeTimeProvider();
        var job = new FakeJob(run => run == 1 ? new InvalidOperationException() : null);
        var service = Build(job, enabled: true, minutes: 1, time);

        await service.StartAsync(TestContext.Current.CancellationToken);
        time.Advance(TimeSpan.FromMinutes(1));
        await WaitForAsync(() => job.Runs == 1);
        time.Advance(TimeSpan.FromMinutes(1));
        await WaitForAsync(() => job.Runs == 2);
        await service.StopAsync(TestContext.Current.CancellationToken);

        Assert.Equal(2, job.Runs);
    }
}
