using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Time.Testing;
using MotoRefugio.Web.Configuration;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.UnitTests.Mail;

public class EmailSenderRegistrationTests
{
    private static ServiceProvider Build(string? sink)
    {
        var settings = new Dictionary<string, string?> { ["Email:Sink"] = sink };
        var configuration = new ConfigurationBuilder().AddInMemoryCollection(settings).Build();
        var services = new ServiceCollection();
        services.AddSingleton<TimeProvider>(new FakeTimeProvider());
        services.AddLogging();
        services.AddSingleton<IHostEnvironment>(new FakeEnvironment());
        services.AddAppOptions(configuration);
        services.AddEmailSender();
        return services.BuildServiceProvider();
    }

    [Theory]
    [InlineData("File", typeof(FileEmailSender))]
    [InlineData("file", typeof(FileEmailSender))]
    [InlineData("Console", typeof(ConsoleEmailSender))]
    [InlineData("CONSOLE", typeof(ConsoleEmailSender))]
    [InlineData("InMemory", typeof(InMemoryEmailSender))]
    [InlineData("inmemory", typeof(InMemoryEmailSender))]
    [InlineData(null, typeof(FileEmailSender))]
    [InlineData("", typeof(FileEmailSender))]
    public void Resolve_ChoosesTheSinkByConfiguration(string? sink, Type expected)
    {
        using var provider = Build(sink);

        var sender = Assert.IsType<RetryingEmailSender>(provider.GetRequiredService<IEmailSender>());
        Assert.IsType(expected, sender.Inner);
    }

    [Fact]
    public void Resolve_InMemoryIsTheSameInstanceForBothServices()
    {
        using var provider = Build("InMemory");

        Assert.Same(
            provider.GetRequiredService<InMemoryEmailSender>(),
            Assert.IsType<RetryingEmailSender>(provider.GetRequiredService<IEmailSender>()).Inner);
    }

    [Fact]
    public void Resolve_BadSinkThrowsWithoutEchoingTheValue()
    {
        var bogus = "sink-" + Guid.NewGuid().ToString("N");
        using var provider = Build(bogus);

        var ex = Assert.Throws<InvalidOperationException>(() => provider.GetRequiredService<IEmailSender>());
        Assert.DoesNotContain(bogus, ex.Message, StringComparison.Ordinal);
    }

    private sealed class FakeEnvironment : IHostEnvironment
    {
        public string EnvironmentName { get; set; } = Environments.Development;

        public string ApplicationName { get; set; } = "test";

        public string ContentRootPath { get; set; } = Path.GetTempPath();

        public Microsoft.Extensions.FileProviders.IFileProvider ContentRootFileProvider { get; set; } = null!;
    }
}
