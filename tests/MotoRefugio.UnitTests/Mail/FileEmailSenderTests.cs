using Microsoft.Extensions.Time.Testing;
using MimeKit;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.UnitTests.Mail;

public sealed class FileEmailSenderTests : IDisposable
{
    private readonly string _dir = EmailTestSupport.NewTempDirectory();
    private readonly FakeTimeProvider _time = new(new DateTimeOffset(2027, 1, 15, 10, 30, 0, TimeSpan.Zero));

    public void Dispose()
    {
        if (Directory.Exists(_dir))
        {
            Directory.Delete(_dir, recursive: true);
        }
    }

    [Fact]
    public async Task Send_CreatesDirectoryAndWritesParsableEml()
    {
        var summary = new StringWriter();
        var sender = new FileEmailSender(Path.Combine(_dir, "outbox"), _time, summary);

        await sender.SendAsync(EmailTestSupport.Message(), TestContext.Current.CancellationToken);

        var file = Assert.Single(Directory.GetFiles(Path.Combine(_dir, "outbox")));
        Assert.EndsWith(".eml", file, StringComparison.Ordinal);
        Assert.StartsWith("20270115103000000-", Path.GetFileName(file), StringComparison.Ordinal);
        var loaded = await MimeMessage.LoadAsync(file, TestContext.Current.CancellationToken);
        Assert.Equal("auto-generated", loaded.Headers["Auto-Submitted"]);
        Assert.Equal("Subject line", loaded.Subject);
        Assert.False(string.IsNullOrEmpty(loaded.MessageId));
    }

    [Fact]
    public async Task Send_SummaryHasNoAddressAndNoSubject()
    {
        var summary = new StringWriter();
        var sender = new FileEmailSender(_dir, _time, summary);

        await sender.SendAsync(EmailTestSupport.Message(), TestContext.Current.CancellationToken);

        var line = summary.ToString().TrimEnd();
        Assert.DoesNotContain('@', line);
        Assert.DoesNotContain("Subject line", line, StringComparison.Ordinal);
        Assert.DoesNotContain('\n', line);
    }

    [Fact]
    public async Task Send_TwoMessagesGetDistinctFiles()
    {
        var sender = new FileEmailSender(_dir, _time, new StringWriter());

        await sender.SendAsync(EmailTestSupport.Message(), TestContext.Current.CancellationToken);
        await sender.SendAsync(EmailTestSupport.Message(), TestContext.Current.CancellationToken);

        Assert.Equal(2, Directory.GetFiles(_dir).Length);
    }
}
