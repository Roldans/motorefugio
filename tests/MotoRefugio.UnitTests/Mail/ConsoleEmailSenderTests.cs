using Microsoft.Extensions.Time.Testing;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.UnitTests.Mail;

public class ConsoleEmailSenderTests
{
    [Fact]
    public async Task Send_PrintsOneLineWithoutAddressSubjectOrBody()
    {
        var summary = new StringWriter();
        var sender = new ConsoleEmailSender(new FakeTimeProvider(), summary);
        var message = EmailTestSupport.Message();

        await sender.SendAsync(message, TestContext.Current.CancellationToken);

        var line = summary.ToString().TrimEnd();
        Assert.DoesNotContain('@', line.Replace(message.MessageId ?? string.Empty, string.Empty, StringComparison.Ordinal));
        Assert.DoesNotContain("Subject line", line, StringComparison.Ordinal);
        Assert.DoesNotContain("Body text", line, StringComparison.Ordinal);
        Assert.DoesNotContain('\n', line);
        Assert.Equal("auto-generated", message.Headers["Auto-Submitted"]);
    }
}
