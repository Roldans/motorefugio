using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Time.Testing;
using MotoRefugio.Web.Domain;
using Xunit;

namespace MotoRefugio.UnitTests.Domain;

public class ClockTests
{
    private static DateOnly Today(string utc)
        => new FakeTimeProvider(DateTimeOffset.Parse(utc, null, System.Globalization.DateTimeStyles.AssumeUniversal)).TodayInMadrid();

    [Theory]
    [InlineData("2026-07-15T21:59:59Z", "2026-07-15")]
    [InlineData("2026-07-15T22:00:00Z", "2026-07-16")]
    [InlineData("2026-01-15T22:59:59Z", "2026-01-15")]
    [InlineData("2026-01-15T23:00:00Z", "2026-01-16")]
    [InlineData("2026-12-31T23:00:00Z", "2027-01-01")]
    [InlineData("2026-03-28T22:59:59Z", "2026-03-28")]
    [InlineData("2026-03-28T23:00:00Z", "2026-03-29")]
    [InlineData("2026-03-29T21:59:59Z", "2026-03-29")]
    [InlineData("2026-03-29T22:00:00Z", "2026-03-30")]
    [InlineData("2026-10-24T21:59:59Z", "2026-10-24")]
    [InlineData("2026-10-24T22:00:00Z", "2026-10-25")]
    [InlineData("2026-10-25T22:59:59Z", "2026-10-25")]
    [InlineData("2026-10-25T23:00:00Z", "2026-10-26")]
    public void TodayInMadrid_UsesTheMadridCalendarDay(string utc, string expected)
        => Assert.Equal(DateOnly.Parse(expected), Today(utc));

    [Theory]
    [InlineData(2026, 8, 31, 2027, 2, 28)]
    [InlineData(2027, 8, 31, 2028, 2, 29)]
    public void AddMonths_ClampsToTheLastDayOfTheMonth(int y, int m, int d, int ey, int em, int ed)
        => Assert.Equal(new DateOnly(ey, em, ed), new DateOnly(y, m, d).AddMonths(6));

    private static TimeProvider Resolve(string environment, string? offset)
    {
        var settings = new Dictionary<string, string?>();
        if (offset is not null)
        {
            settings["Clock:OffsetDays"] = offset;
        }

        var config = new ConfigurationBuilder().AddInMemoryCollection(settings).Build();
        var env = new FakeEnv(environment);
        using var provider = new ServiceCollection().AddClock(config, env).BuildServiceProvider();
        return provider.GetRequiredService<TimeProvider>();
    }

    private sealed class FakeEnv(string name) : IHostEnvironment
    {
        public string EnvironmentName { get; set; } = name;

        public string ApplicationName { get; set; } = "Test";

        public string ContentRootPath { get; set; } = ".";

        public IFileProvider ContentRootFileProvider { get; set; } = new NullFileProvider();
    }

    [Fact]
    public void AddClock_DevelopmentWithOffset_RegistersAnOffsetProvider()
    {
        var time = Resolve("Development", "5");
        Assert.IsType<OffsetTimeProvider>(time);
        var shift = time.TodayInMadrid().DayNumber - TimeProvider.System.TodayInMadrid().DayNumber;
        Assert.InRange(shift, 4, 5);
    }

    [Theory]
    [InlineData("Production", "5")]
    [InlineData("Development", "0")]
    [InlineData("Development", null)]
    [InlineData("Development", "abcSENTINEL")]
    public void AddClock_OtherwiseRegistersTheSystemProvider(string environment, string? offset)
        => Assert.Same(TimeProvider.System, Resolve(environment, offset));

    [Fact]
    public void OffsetTimeProvider_ShiftsTodayByTheConfiguredDays()
    {
        var inner = new FakeTimeProvider(new DateTimeOffset(2026, 6, 10, 12, 0, 0, TimeSpan.Zero));
        Assert.Equal(new DateOnly(2026, 6, 15), new OffsetTimeProvider(inner, 5).TodayInMadrid());
        Assert.Equal(new DateOnly(2026, 6, 7), new OffsetTimeProvider(inner, -3).TodayInMadrid());
    }
}
