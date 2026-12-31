using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Cli;

/// <summary>
/// The set-moderator CLI verb: marks the named account as a moderator. It sets only that account and clears no
/// other. The moderator claim is issued at sign-in, so it takes effect at the account's next magic-link sign-in.
/// </summary>
public static class SetModerator
{
    public static int RunVerb(string email, IConfiguration config, TextWriter stdout, TextWriter stderr)
    {
        ArgumentNullException.ThrowIfNull(config);
        ArgumentNullException.ThrowIfNull(stdout);
        ArgumentNullException.ThrowIfNull(stderr);
        var connectionString = config.GetConnectionString("Main");
        if (string.IsNullOrWhiteSpace(connectionString))
        {
            stderr.WriteLine("ConnectionStrings:Main is required.");
            return CommandRunner.ConfigInvalid;
        }

        var normalised = (email ?? string.Empty).Trim().ToLowerInvariant();
        try
        {
            using var db = new AppDbContext(new DbContextOptionsBuilder<AppDbContext>().UseNpgsql(connectionString).Options);
            var account = db.Set<Account>().FirstOrDefault(a => a.Email.ToLower() == normalised);
            if (account is null)
            {
                stderr.WriteLine("No account has that address.");
                return CommandRunner.AccountNotFound;
            }

            account.IsModerator = true;
            db.SaveChanges();
        }
        catch (Exception ex)
        {
            // Only the type: provider messages can echo the connection string.
            stderr.WriteLine("Setting the moderator failed: " + ex.GetType().Name);
            return CommandRunner.DatabaseError;
        }

        stdout.WriteLine("Moderator set");
        return CommandRunner.Ok;
    }
}
