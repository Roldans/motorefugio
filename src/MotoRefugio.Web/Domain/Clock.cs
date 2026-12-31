using MotoRefugio.Web.Configuration;

namespace MotoRefugio.Web.Domain;

/// <summary>Shifts the wrapped provider's UTC time by a whole number of days. Development only.</summary>
public sealed class OffsetTimeProvider : TimeProvider
{
    private readonly TimeProvider _inner;
    private readonly TimeSpan _offset;

    public OffsetTimeProvider(TimeProvider inner, int offsetDays)
    {
        _inner = inner;
        _offset = TimeSpan.FromDays(offsetDays);
    }

    public override DateTimeOffset GetUtcNow() => _inner.GetUtcNow() + _offset;

    // The time zone and the timers are the inner provider's: only "now" is shifted.
    public override TimeZoneInfo LocalTimeZone => _inner.LocalTimeZone;

    public override long GetTimestamp() => _inner.GetTimestamp();

    public override long TimestampFrequency => _inner.TimestampFrequency;

    public override ITimer CreateTimer(TimerCallback callback, object? state, TimeSpan dueTime, TimeSpan period)
        => _inner.CreateTimer(callback, state, dueTime, period);
}

public static class Clock
{
    public static TimeZoneInfo Madrid { get; } = FindMadrid();

    /// <summary>The calendar date in Europe/Madrid, as a date-only value.</summary>
    public static DateOnly TodayInMadrid(this TimeProvider time)
    {
        var local = TimeZoneInfo.ConvertTime(time.GetUtcNow(), Madrid);
        return DateOnly.FromDateTime(local.DateTime);
    }

    public static IServiceCollection AddClock(
        this IServiceCollection services, IConfiguration configuration, IHostEnvironment environment)
    {
        services.AddSingleton(CreateProvider(configuration, environment.IsDevelopment()));
        return services;
    }

    public static TimeProvider CreateProvider(IConfiguration configuration, bool isDevelopment)
    {
        var offsetDays = AppSettings.ReadInt(configuration, "Clock:OffsetDays", 0);
        return isDevelopment && offsetDays != 0
            ? new OffsetTimeProvider(TimeProvider.System, offsetDays)
            : TimeProvider.System;
    }

    private static TimeZoneInfo FindMadrid()
    {
        try
        {
            return TimeZoneInfo.FindSystemTimeZoneById("Europe/Madrid");
        }
        catch (TimeZoneNotFoundException)
        {
            return TimeZoneInfo.FindSystemTimeZoneById("Romance Standard Time");
        }
    }
}
