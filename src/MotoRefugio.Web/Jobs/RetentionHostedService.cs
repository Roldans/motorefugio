using Microsoft.Extensions.Options;
using MotoRefugio.Web.Configuration;

namespace MotoRefugio.Web.Jobs;

/// <summary>Runs the retention job every Jobs:RetentionMinutes. The first run is the startup gate's.</summary>
public sealed partial class RetentionHostedService(
    IServiceScopeFactory scopes,
    IOptions<JobsOptions> options,
    TimeProvider time,
    ILogger<RetentionHostedService> logger) : BackgroundService
{
    private PeriodicTimer? _timer;

    public override Task StartAsync(CancellationToken cancellationToken)
    {
        // Created here, not in ExecuteAsync, so the timer exists before StartAsync returns.
        var jobs = options.Value;
        if (jobs.Enabled)
        {
            _timer = new PeriodicTimer(TimeSpan.FromMinutes(jobs.RetentionMinutes), time);
        }

        return base.StartAsync(cancellationToken);
    }

    public override void Dispose()
    {
        _timer?.Dispose();
        base.Dispose();
        GC.SuppressFinalize(this);
    }

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        var timer = _timer;
        if (timer is null)
        {
            return;
        }

        try
        {
            while (await timer.WaitForNextTickAsync(stoppingToken))
            {
                await RunSafelyAsync(stoppingToken);
            }
        }
        catch (OperationCanceledException) when (stoppingToken.IsCancellationRequested)
        {
        }
    }

    private async Task RunSafelyAsync(CancellationToken ct)
    {
        try
        {
            await using var scope = scopes.CreateAsyncScope();
            await scope.ServiceProvider.GetRequiredService<IRetentionJob>().RunOnceAsync(ct);
        }
        catch (OperationCanceledException) when (ct.IsCancellationRequested)
        {
            throw;
        }
        catch (Exception ex)
        {
            LogFailed(logger, ex.GetType().Name);
        }
    }

    [LoggerMessage(Level = LogLevel.Error, Message = "Retention run failed: {ErrorType}")]
    private static partial void LogFailed(ILogger logger, string errorType);
}
