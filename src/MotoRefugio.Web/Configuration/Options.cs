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
