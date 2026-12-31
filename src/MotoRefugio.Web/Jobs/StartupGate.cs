using Microsoft.Extensions.Options;
using MotoRefugio.Web.Configuration;

namespace MotoRefugio.Web.Jobs;

public static class StartupGate
{
    /// <summary>
    /// Runs the retention job once before the host takes requests, so a host that slept catches up first.
    /// A lease or database failure stops startup (fail closed); a failing rule is logged (rule number and
    /// exception type) and the host starts. T097 adds the DeletionJournal replay before this run.
    /// </summary>
    public static async Task RunAsync(IServiceProvider services, CancellationToken ct)
    {
        if (!services.GetRequiredService<IOptions<JobsOptions>>().Value.Enabled)
        {
            return;
        }

        await using var scope = services.CreateAsyncScope();
        await scope.ServiceProvider.GetRequiredService<IRetentionJob>().RunOnceAsync(ct);
    }
}
