using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;

namespace MotoRefugio.Web.Cli;

/// <summary>
/// The seed-synthetic CLI verb: loads synthetic data for development and tests. It runs only in Development, refuses everywhere else and only
/// ever uses addresses under <see cref="Domain"/>. Later stories add the rows it creates.
/// </summary>
public static class SeedSynthetic
{
    public const string Domain = "@example.invalid";

    public static string Address(string localPart)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(localPart);
        return RequireSynthetic(localPart + Domain);
    }

    public static string RequireSynthetic(string email)
    {
        ArgumentNullException.ThrowIfNull(email);
        if (!email.EndsWith(Domain, StringComparison.OrdinalIgnoreCase)
            || email.Length == Domain.Length
            || email.IndexOf('@') != email.Length - Domain.Length)
        {
            throw new ArgumentException("Seed data may only use synthetic addresses.", nameof(email));
        }

        return email;
    }

    public static int RunVerb(IConfiguration config, string environmentName, TextWriter stdout, TextWriter stderr)
    {
        ArgumentNullException.ThrowIfNull(config);
        ArgumentNullException.ThrowIfNull(stdout);
        ArgumentNullException.ThrowIfNull(stderr);
        if (!string.Equals(environmentName, Environments.Development, StringComparison.OrdinalIgnoreCase))
        {
            stderr.WriteLine("seed-synthetic runs only in Development; it refuses to run in Production or any other environment.");
            return CommandRunner.Refused;
        }

        var connectionString = config.GetConnectionString("Main");
        if (string.IsNullOrWhiteSpace(connectionString))
        {
            stderr.WriteLine("ConnectionStrings:Main is required.");
            return CommandRunner.ConfigInvalid;
        }

        try
        {
            using var db = new AppDbContext(new DbContextOptionsBuilder<AppDbContext>().UseNpgsql(connectionString).Options);
            var count = Seed(db);
            stdout.WriteLine($"Synthetic seed done ({count} accounts)");
            return CommandRunner.Ok;
        }
        catch (Exception ex)
        {
            // Only the type: provider messages can echo the connection string.
            stderr.WriteLine("Synthetic seed failed: " + ex.GetType().Name);
            return CommandRunner.DatabaseError;
        }
    }

    // Later stories add their rows here; the skeleton checks the database is reachable and creates nothing.
    private static int Seed(AppDbContext db)
    {
        if (!db.Database.CanConnect())
        {
            throw new InvalidOperationException("The database is not reachable.");
        }

        return 0;
    }
}
