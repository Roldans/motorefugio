using MimeKit;

namespace MotoRefugio.Web.Mail;

/// <summary>Test sink: keeps every message for assertions.</summary>
public sealed class InMemoryEmailSender(TimeProvider time) : IEmailSender
{
    private readonly Lock _gate = new();
    private readonly List<MimeMessage> _sent = [];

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

    public Task SendAsync(MimeMessage message, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(message);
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
        }
    }
}
