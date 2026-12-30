using System.Globalization;
using Microsoft.Extensions.Options;

namespace MotoRefugio.Web.Configuration;

/// <summary>Plain snapshot of the settings under validation.</summary>
public sealed record AppSettings(
    string EnvironmentName,
    ConnectionStringsOptions ConnectionStrings,
    SecurityOptions Security,
    EmailOptions Email,
    JobsOptions Jobs,
    ClockOptions Clock,
    RetentionOptions Retention)
{
    public IReadOnlyList<string> ParseErrors { get; init; } = [];

    public static AppSettings From(IConfiguration configuration, string environmentName)
    {
        var errors = new List<string>();
        var jobs = new JobsOptions();
        jobs.Enabled = ReadBool(configuration, "Jobs:Enabled", jobs.Enabled, errors);
        jobs.RetentionMinutes = ReadInt(configuration, "Jobs:RetentionMinutes", jobs.RetentionMinutes, errors);
        jobs.RelaySeconds = ReadInt(configuration, "Jobs:RelaySeconds", jobs.RelaySeconds, errors);
        var clock = new ClockOptions { OffsetDays = ReadInt(configuration, "Clock:OffsetDays", 0, errors) };
        var retention = new RetentionOptions
        {
            ProofDays = ReadNullableInt(configuration, "Retention:ProofDays", errors),
        };
        return new AppSettings(
            environmentName,
            new ConnectionStringsOptions { Main = configuration["ConnectionStrings:Main"] },
            new SecurityOptions { AbuseKey = configuration["Security:AbuseKey"] },
            new EmailOptions { Sink = configuration["Email:Sink"] },
            jobs,
            clock,
            retention)
        {
            ParseErrors = errors,
        };
    }

    /// <summary>Reads an integer; a bad value is reported by key only and the default is returned.</summary>
    public static int ReadInt(IConfiguration configuration, string key, int fallback, List<string>? errors = null)
        => ReadNullableInt(configuration, key, errors) ?? fallback;

    public static int? ReadNullableInt(IConfiguration configuration, string key, List<string>? errors)
    {
        var raw = configuration[key];
        if (string.IsNullOrWhiteSpace(raw))
        {
            return null;
        }

        if (int.TryParse(raw, NumberStyles.Integer, CultureInfo.InvariantCulture, out var value))
        {
            return value;
        }

        errors?.Add($"{key} must be a valid integer.");
        return null;
    }

    private static bool ReadBool(IConfiguration configuration, string key, bool fallback, List<string> errors)
    {
        var raw = configuration[key];
        if (string.IsNullOrWhiteSpace(raw))
        {
            return fallback;
        }

        if (bool.TryParse(raw, out var value))
        {
            return value;
        }

        errors.Add($"{key} must be a valid boolean.");
        return fallback;
    }
}

/// <summary>
/// Validates settings. Messages name keys only and never include a configured value.
/// </summary>
public static class AppSettingsValidator
{
    public const int MinAbuseKeyLength = 32;

    public static bool TryParseSink(string? value, out EmailSink sink)
        => Enum.TryParse(value, ignoreCase: true, out sink) && Enum.IsDefined(sink) && !int.TryParse(value, out _);

    public static IReadOnlyList<string> Validate(AppSettings s, bool requireSecrets)
    {
        var errors = new List<string>(s.ParseErrors);
        var production = string.Equals(s.EnvironmentName, "Production", StringComparison.OrdinalIgnoreCase);
        var development = string.Equals(s.EnvironmentName, "Development", StringComparison.OrdinalIgnoreCase);

        if (s.Retention.ProofDays is null)
        {
            if (production)
            {
                errors.Add("Retention:ProofDays is required in Production (pending legal decision TODO(RETENTION_PROOF)).");
            }
        }
        else if (s.Retention.ProofDays < 1)
        {
            errors.Add("Retention:ProofDays must be a whole number of days, 1 or more.");
        }

        if (s.Clock.OffsetDays != 0 && !development)
        {
            errors.Add("Clock:OffsetDays must be 0 outside Development.");
        }

        if (string.IsNullOrWhiteSpace(s.Email.Sink))
        {
            if (!development)
            {
                errors.Add("Email:Sink is required outside Development (File, Console or InMemory).");
            }
        }
        else if (!TryParseSink(s.Email.Sink, out _))
        {
            errors.Add("Email:Sink must be one of File, Console or InMemory.");
        }

        if (s.Jobs.RetentionMinutes < 1)
        {
            errors.Add("Jobs:RetentionMinutes must be 1 or more.");
        }

        if (s.Jobs.RelaySeconds < 1)
        {
            errors.Add("Jobs:RelaySeconds must be 1 or more.");
        }

        var needSecrets = requireSecrets || production;
        if (needSecrets && string.IsNullOrWhiteSpace(s.ConnectionStrings.Main))
        {
            errors.Add("ConnectionStrings:Main is required.");
        }

        if (needSecrets && string.IsNullOrWhiteSpace(s.Security.AbuseKey))
        {
            errors.Add("Security:AbuseKey is required.");
        }
        else if (!string.IsNullOrWhiteSpace(s.Security.AbuseKey) && s.Security.AbuseKey.Length < MinAbuseKeyLength)
        {
            errors.Add($"Security:AbuseKey must be at least {MinAbuseKeyLength} characters.");
        }

        return errors;
    }
}

// Registered as IValidateOptions<RetentionOptions> but validates the whole settings; ValidateOnStart on
// RetentionOptions is the single startup hook for all of it.
public sealed class AppSettingsValidateOptions(IConfiguration configuration, IHostEnvironment environment)
    : IValidateOptions<RetentionOptions>
{
    public ValidateOptionsResult Validate(string? name, RetentionOptions options)
    {
        var errors = AppSettingsValidator.Validate(
            AppSettings.From(configuration, environment.EnvironmentName), requireSecrets: false);
        return errors.Count == 0 ? ValidateOptionsResult.Success : ValidateOptionsResult.Fail(errors);
    }
}

public static class OptionsRegistration
{
    public static IServiceCollection AddAppOptions(this IServiceCollection services, IConfiguration configuration)
    {
        services.Configure<ConnectionStringsOptions>(configuration.GetSection(ConnectionStringsOptions.SectionName));
        services.Configure<SecurityOptions>(configuration.GetSection(SecurityOptions.SectionName));
        services.Configure<EmailOptions>(configuration.GetSection(EmailOptions.SectionName));
        services.Configure<JobsOptions>(configuration.GetSection(JobsOptions.SectionName));
        services.Configure<ClockOptions>(configuration.GetSection(ClockOptions.SectionName));
        services.AddOptions<RetentionOptions>()
            .Configure(o => o.ProofDays = AppSettings.ReadNullableInt(configuration, "Retention:ProofDays", null))
            .ValidateOnStart();
        services.AddSingleton<IValidateOptions<RetentionOptions>, AppSettingsValidateOptions>();
        services.AddOptions<RateLimitingOptions>()
            .Bind(configuration.GetSection(RateLimitingOptions.SectionName))
            .Validate(o => o.IsValid(), "RateLimiting values must all be at least 1.")
            .ValidateOnStart();
        return services;
    }
}
