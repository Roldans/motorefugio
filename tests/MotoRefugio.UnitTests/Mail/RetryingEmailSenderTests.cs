using System.Net.Sockets;
using MailKit;
using MailKit.Net.Smtp;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Time.Testing;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.UnitTests.Mail;

public class RetryingEmailSenderTests
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private static (RetryingEmailSender Sender, InMemoryEmailSender Inner, FakeTimeProvider Time) Build()
    {
        var time = new FakeTimeProvider();
        var inner = new InMemoryEmailSender(time);
        var scopes = new ServiceCollection().BuildServiceProvider().GetRequiredService<IServiceScopeFactory>();
        return (new RetryingEmailSender(inner, scopes, time, NullLogger<RetryingEmailSender>.Instance), inner, time);
    }

    private static async Task WaitForAsync(Func<bool> condition)
    {
        for (var i = 0; i < 1000 && !condition(); i++)
        {
            await Task.Delay(10, Ct);
        }

        Assert.True(condition());
    }

    [Fact]
    public async Task Success_SendsOnceWithoutRetry()
    {
        var (sender, inner, _) = Build();

        await sender.SendAsync(EmailTestSupport.Message(), new EmailContext("E01", null), Ct);

        Assert.Single(inner.Sent);
        Assert.Equal(0, sender.PendingCount);
    }

    [Fact]
    public async Task Failure_ReturnsNormallyThenRetriesAfterOneMinute()
    {
        var (sender, inner, time) = Build();
        inner.FailNext(1, new TimeoutException());

        await sender.SendAsync(EmailTestSupport.Message(), new EmailContext("E01", null), Ct);
        Assert.Empty(inner.Sent);
        Assert.Equal(1, sender.PendingCount);

        time.Advance(TimeSpan.FromSeconds(59));
        Assert.Single(inner.AttemptTimes);

        time.Advance(TimeSpan.FromSeconds(1));
        await sender.WhenIdleAsync();

        Assert.Single(inner.Sent);
        Assert.Equal(2, inner.AttemptTimes.Count);
    }

    [Fact]
    public async Task Failure_SchedulesAttemptsAtOneFiveAndThirtyMinutes()
    {
        var (sender, inner, time) = Build();
        inner.FailAlways(new TimeoutException());
        var start = time.GetUtcNow();

        await sender.SendAsync(EmailTestSupport.Message(), Ct);
        foreach (var step in new[] { 1, 5, 30 })
        {
            var expected = inner.AttemptTimes.Count + 1;
            time.Advance(TimeSpan.FromMinutes(step));
            await WaitForAsync(() => inner.AttemptTimes.Count == expected);
        }

        Assert.Equal(
            [start, start.AddMinutes(1), start.AddMinutes(6), start.AddMinutes(36)],
            inner.AttemptTimes);
        sender.Dispose();
    }

    [Fact]
    public async Task CallerCancellation_IsRethrownWithoutRetry()
    {
        var (sender, inner, _) = Build();
        using var cts = new CancellationTokenSource();
        inner.FailAlways(new OperationCanceledException(cts.Token));
        await cts.CancelAsync();

        await Assert.ThrowsAnyAsync<OperationCanceledException>(
            () => sender.SendAsync(EmailTestSupport.Message(), cts.Token));

        Assert.Equal(0, sender.PendingCount);
    }

    [Fact]
    public async Task Dispose_CancelsPendingRetries()
    {
        var (sender, inner, _) = Build();
        inner.FailAlways(new TimeoutException());
        await sender.SendAsync(EmailTestSupport.Message(), Ct);

        sender.Dispose();
        await sender.WhenIdleAsync();

        Assert.Single(inner.AttemptTimes);
    }

    [Fact]
    public void ErrorKind_MapsTheFailureClasses()
    {
        Assert.Equal("smtp_5xx", EmailErrorKind.From(new SmtpCommandException(SmtpErrorCode.RecipientNotAccepted, SmtpStatusCode.MailboxUnavailable, "x")));
        Assert.Equal("smtp_4xx", EmailErrorKind.From(new SmtpCommandException(SmtpErrorCode.RecipientNotAccepted, SmtpStatusCode.MailboxBusy, "x")));
        Assert.Equal("timeout", EmailErrorKind.From(new TimeoutException()));
        Assert.Equal("connection", EmailErrorKind.From(new IOException()));
        Assert.Equal("connection", EmailErrorKind.From(new SocketException()));
        Assert.Equal("connection", EmailErrorKind.From(new SmtpProtocolException("x")));
        Assert.Equal("auth", EmailErrorKind.From(new MailKit.Security.AuthenticationException("x")));
        Assert.Equal("error", EmailErrorKind.From(new InvalidOperationException("x")));
    }
}
