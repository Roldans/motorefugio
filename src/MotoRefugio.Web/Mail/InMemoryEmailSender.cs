using MimeKit;

namespace MotoRefugio.Web.Mail;

/// <summary>Test sink: keeps every message for assertions.</summary>
public sealed class InMemoryEmailSender(TimeProvider time) : IEmailSender
{
    private readonly Lock _gate = new();
    private readonly List<MimeMessage> _sent = [];
    private readonly List<DateTimeOffset> _attempts = [];
    private Exception? _failure;
    private int _failuresLeft;

    public IReadOnlyList<MimeMessage> Sent
    {
        get
        {
            lock (_gate)
            {
                return [.. _sent];
            }
        }
    }

    /// <summary>When every send was attempted, failed ones included.</summary>
    public IReadOnlyList<DateTimeOffset> AttemptTimes
    {
        get
        {
            lock (_gate)
            {
                return [.. _attempts];
            }
        }
    }

    /// <summary>The next <paramref name="count"/> sends throw <paramref name="exception"/> before recording.</summary>
    public void FailNext(int count, Exception exception)
    {
        ArgumentNullException.ThrowIfNull(exception);
        lock (_gate)
        {
            _failure = exception;
            _failuresLeft = count;
        }
    }

    public void FailAlways(Exception exception) => FailNext(int.MaxValue, exception);

    public void StopFailing()
    {
        lock (_gate)
        {
            _failure = null;
            _failuresLeft = 0;
        }
    }

    public Task SendAsync(MimeMessage message, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(message);
        lock (_gate)
        {
            _attempts.Add(time.GetUtcNow());
            if (_failure is not null && _failuresLeft > 0)
            {
                _failuresLeft--;
                throw _failure;
            }
        }

        EmailHeaders.ApplyCommon(message, time);
        lock (_gate)
        {
            _sent.Add(message);
        }

        return Task.CompletedTask;
    }

    public void Clear()
    {
        lock (_gate)
        {
            _sent.Clear();
            _attempts.Clear();
        }
    }
}
