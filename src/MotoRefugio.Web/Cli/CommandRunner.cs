using MotoRefugio.Web.Configuration;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Jobs;

namespace MotoRefugio.Web.Cli;

public static class CommandRunner
{
    public const int Ok = 0;
    public const int ConfigInvalid = 1;
    public const int UnknownVerb = 2;
    public const int NotImplemented = 3;
    public const int DatabaseError = 4;
    public const int AccountNotFound = 5;
    public const int Refused = 6;
    public const int Usage = 64;

    private static readonly (string Verb, string Task, string Usage)[] Verbs =
    [
        ("migrate", "T011", "migrate"),
        ("check-config", "T009", "check-config"),
        ("run-job", "T037", "run-job retention|relay"),
        ("seed-synthetic", "T043", "seed-synthetic"),
        ("set-moderator", "T042", "set-moderator <email>"),
        ("load-cities", "T051", "load-cities <csv>"),
    ];

    public static IReadOnlyList<string> VerbNames { get; } = Verbs.Select(v => v.Verb).ToArray();

    public static bool IsVerb(string[] args)
        => args.Length > 0
           && !string.IsNullOrEmpty(args[0])
           && args[0][0] is not ('-' or '/')
           && !args[0].Contains('=');

    public static int Run(
        string[] args, IConfiguration config, string environmentName, TextWriter stdout, TextWriter stderr)
    {
        var verb = args.Length > 0 ? args[0] : string.Empty;
        var entry = Verbs.FirstOrDefault(v => string.Equals(v.Verb, verb, StringComparison.Ordinal));
        if (entry.Verb is null)
        {
            stderr.WriteLine("Unknown command. Known commands: " + string.Join(", ", VerbNames));
            return UnknownVerb;
        }

        if (!HasValidArguments(entry.Verb, args))
        {
            stderr.WriteLine("Usage: " + entry.Usage);
            return Usage;
        }

        if (entry.Verb == "check-config")
        {
            return CheckConfig(config, environmentName, stdout, stderr);
        }

        if (entry.Verb == "migrate")
        {
            return Migrate(config, stdout, stderr);
        }

        if (entry.Verb == "run-job")
        {
            return JobRunner.RunVerb(args[1], config, environmentName, stdout, stderr);
        }

        if (entry.Verb == "seed-synthetic")
        {
            return SeedSynthetic.RunVerb(config, environmentName, stdout, stderr);
        }

        if (entry.Verb == "set-moderator")
        {
            return SetModerator.RunVerb(args[1], config, stdout, stderr);
        }

        if (entry.Verb == "load-cities")
        {
            return LoadCities.RunVerb(args[1], config, stdout, stderr);
        }

        stderr.WriteLine($"'{entry.Verb}' is not implemented yet (task {entry.Task}).");
        return NotImplemented;
    }

    private static bool HasValidArguments(string verb, string[] args) => verb switch
    {
        "run-job" => args.Length == 2 && args[1] is "retention" or "relay",
        "set-moderator" or "load-cities" => args.Length == 2 && !string.IsNullOrWhiteSpace(args[1]),
        _ => args.Length == 1,
    };

    private static int Migrate(IConfiguration config, TextWriter stdout, TextWriter stderr)
    {
        var connectionString = config.GetConnectionString("Main");
        if (string.IsNullOrWhiteSpace(connectionString))
        {
            stderr.WriteLine("ConnectionStrings:Main is required.");
            return ConfigInvalid;
        }

        try
        {
            DatabaseMigrator.Migrate(connectionString);
        }
        catch (Exception ex)
        {
            // Only the type: provider messages can echo the connection string.
            stderr.WriteLine("Migration failed: " + ex.GetType().Name);
            return DatabaseError;
        }

        stdout.WriteLine("Migrations applied");
        return Ok;
    }

    private static int CheckConfig(IConfiguration config, string environmentName, TextWriter stdout, TextWriter stderr)
    {
        var errors = AppSettingsValidator.Validate(AppSettings.From(config, environmentName), requireSecrets: true);
        if (errors.Count == 0)
        {
            stdout.WriteLine("Configuration OK");
            return Ok;
        }

        foreach (var error in errors)
        {
            stderr.WriteLine(error);
        }

        return ConfigInvalid;
    }
}
