using Microsoft.Extensions.Time.Testing;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.UnitTests.Mail;

public class InMemoryEmailSenderTests
{
    [Fact]
    public async Task Send_CapturesMessagesWithTheCommonHeader()
    {
        var sender = new InMemoryEmailSender(new FakeTimeProvider());

        await sender.SendAsync(EmailTestSupport.Message("one"), TestContext.Current.CancellationToken);
        await sender.SendAsync(EmailTestSupport.Message("two"), TestContext.Current.CancellationToken);

        Assert.Equal(["one", "two"], sender.Sent.Select(m => m.Subject));
        Assert.All(sender.Sent, m => Assert.Equal("auto-generated", m.Headers["Auto-Submitted"]));
    }

    [Fact]
    public async Task Clear_EmptiesTheList()
    {
        var sender = new InMemoryEmailSender(new FakeTimeProvider());
        await sender.SendAsync(EmailTestSupport.Message(), TestContext.Current.CancellationToken);

        sender.Clear();

        Assert.Empty(sender.Sent);
    }

    [Fact]
    public async Task Send_IsSafeFromManyThreads()
    {
        var sender = new InMemoryEmailSender(new FakeTimeProvider());
        var ct = TestContext.Current.CancellationToken;

        await Task.WhenAll(Enumerable.Range(0, 50).Select(_ => Task.Run(() => sender.SendAsync(EmailTestSupport.Message(), ct), ct)));

        Assert.Equal(50, sender.Sent.Count);
    }

    [Fact]
    public async Task FailNext_ThrowsBeforeRecordingThenSucceeds()
    {
        var sender = new InMemoryEmailSender(new FakeTimeProvider());
        sender.FailNext(2, new TimeoutException());
        var ct = TestContext.Current.CancellationToken;

        await Assert.ThrowsAsync<TimeoutException>(() => sender.SendAsync(EmailTestSupport.Message(), ct));
        await Assert.ThrowsAsync<TimeoutException>(() => sender.SendAsync(EmailTestSupport.Message(), ct));
        await sender.SendAsync(EmailTestSupport.Message("ok"), ct);

        Assert.Equal(["ok"], sender.Sent.Select(m => m.Subject));
        Assert.Equal(3, sender.AttemptTimes.Count);
    }

    [Fact]
    public async Task FailAlways_ThrowsUntilStopFailing()
    {
        var sender = new InMemoryEmailSender(new FakeTimeProvider());
        sender.FailAlways(new TimeoutException());
        var ct = TestContext.Current.CancellationToken;

        await Assert.ThrowsAsync<TimeoutException>(() => sender.SendAsync(EmailTestSupport.Message(), ct));
        sender.StopFailing();
        await sender.SendAsync(EmailTestSupport.Message(), ct);

        Assert.Single(sender.Sent);
    }
}
