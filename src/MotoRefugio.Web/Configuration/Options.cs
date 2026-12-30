namespace MotoRefugio.Web.Configuration;

public enum EmailSink
{
    File,
    Console,
    InMemory,
}

public sealed class SecurityOptions
{
    public const string SectionName = "Security";

    public string? AbuseKey { get; set; }
}

public sealed class EmailOptions
{
    public const string SectionName = "Email";

    public string? Sink { get; set; }

    /// <summary>Directory for the File sink; relative paths resolve against the content root.</summary>
    public string OutboxDirectory { get; set; } = ".mail/outbox";

    /// <summary>Sender address placed in From; replace once the sending domain is decided.</summary>
    public string FromAddress { get; set; } = "no-reply@example.invalid";

    /// <summary>Project contact shown in every email footer. Required when an email is rendered.</summary>
    public string? ContactAddress { get; set; }

    /// <summary>Absolute site root used for links in emails. Required when an email is rendered.</summary>
    public string? PublicBaseUrl { get; set; }
}

public sealed class JobsOptions
{
    public const string SectionName = "Jobs";

    public bool Enabled { get; set; } = true;

    public int RetentionMinutes { get; set; } = 60;

    public int RelaySeconds { get; set; } = 60;
}

public sealed class ClockOptions
{
    public const string SectionName = "Clock";

    public int OffsetDays { get; set; }
}

public sealed class RetentionOptions
{
    public const string SectionName = "Retention";

    public int? ProofDays { get; set; }
}

public sealed class ConnectionStringsOptions
{
    public const string SectionName = "ConnectionStrings";

    public string? Main { get; set; }
}

public sealed class RateLimitingOptions
{
    public const string SectionName = "RateLimiting";

    /// <summary>Sign-in POSTs allowed per IP address in one window.</summary>
    public int SignInPerIpPermits { get; set; } = 10;

    /// <summary>Report POSTs allowed per IP address in one window.</summary>
    public int ReportPerIpPermits { get; set; } = 10;

    /// <summary>Length of the per-IP window in seconds.</summary>
    public int WindowSeconds { get; set; } = 60;

    /// <summary>Sign-in requests allowed per email hash in one email window.</summary>
    public int SignInPerEmailPermits { get; set; } = 5;

    /// <summary>Length of the per-email window in minutes.</summary>
    public int SignInPerEmailWindowMinutes { get; set; } = 60;

    public bool IsValid()
        => SignInPerIpPermits >= 1 && ReportPerIpPermits >= 1 && WindowSeconds >= 1
            && SignInPerEmailPermits >= 1 && SignInPerEmailWindowMinutes >= 1;
}
