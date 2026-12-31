using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Cli;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Domain;

namespace MotoRefugio.Web.Jobs;

/// <summary>The run-job CLI verb: runs one job once and exits.</summary>
public static class JobRunner
{
    public static int RunVerb(
        string job, IConfiguration config, string environmentName, TextWriter stdout, TextWriter stderr)
    {
        if (job == JobNames.Relay)
        {
            stderr.WriteLine("relay job is not implemented yet (task T086).");
            return CommandRunner.NotImplemented;
        }

        var connectionString = config.GetConnectionString("Main");
        if (string.IsNullOrWhiteSpace(connectionString))
        {
            stderr.WriteLine("ConnectionStrings:Main is required.");
            return CommandRunner.ConfigInvalid;
        }

        try
        {
            using var provider = BuildProvider(connectionString, config, environmentName);
            using var scope = provider.CreateScope();
            var result = scope.ServiceProvider.GetRequiredService<IRetentionJob>()
                .RunOnceAsync(CancellationToken.None).GetAwaiter().GetResult();
            Print(result, stdout, stderr);
            return ExitCodeFor(result);
        }
        catch (Exception ex)
        {
            // Only the type: provider messages can echo the connection string.
            stderr.WriteLine("Retention run failed: " + ex.GetType().Name);
            return CommandRunner.DatabaseError;
        }
    }

    /// <summary>A skipped run (lease held) is success; a run in which a rule threw is a failure.</summary>
    public static int ExitCodeFor(RetentionRunResult result)
        => result.Acquired && result.Failed ? CommandRunner.DatabaseError : CommandRunner.Ok;

    private static ServiceProvider BuildProvider(string connectionString, IConfiguration config, string environmentName)
    {
        var services = new ServiceCollection();
        services.AddLogging();
        services.AddSingleton(Clock.CreateProvider(config, string.Equals(environmentName, Environments.Development, StringComparison.Ordinal)));
        services.AddDbContext<AppDbContext>(options => options.UseNpgsql(connectionString));
        services.AddJobs();
        return services.BuildServiceProvider();
    }

    public static void Print(RetentionRunResult result, TextWriter stdout, TextWriter stderr)
    {
        if (!result.Acquired)
        {
            stdout.WriteLine("Retention run skipped (lease held)");
            return;
        }

        var parts = result.Counts.OrderBy(c => c.Key).Select(c => $"rule{c.Key}={c.Value}");
        stdout.WriteLine("Retention run: " + string.Join(" ", parts) + (result.Failed ? " (some rules failed)" : string.Empty));
        foreach (var failure in result.FailedRules.OrderBy(f => f.Key))
        {
            stderr.WriteLine($"Retention rule {failure.Key} failed: {failure.Value}");
        }
    }
}
