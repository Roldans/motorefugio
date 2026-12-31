using System.Collections.Concurrent;
using Microsoft.EntityFrameworkCore;
using MimeKit;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Mail;

/// <summary>
/// Sends once inline; on failure retries in the background (1, 5 and 30 minutes apart, four attempts in all),
/// then records one EmailFailure row (FR-057). The queue is in memory: a restart loses pending retries.
/// </summary>
public sealed partial class RetryingEmailSender(
    IEmailSender inner,
    IServiceScopeFactory scopes,
    TimeProvider time,
    ILogger<RetryingEmailSender> logger) : IEmailSender, IDisposable
{
    public static readonly IReadOnlyList<TimeSpan> Delays =
        [TimeSpan.FromMinutes(1), TimeSpan.FromMinutes(5), TimeSpan.FromMinutes(30)];

    private readonly CancellationTokenSource _stop = new();
    private int _disposed;
    private readonly ConcurrentDictionary<Task, byte> _pending = new();

    public IEmailSender Inner => inner;

    public int PendingCount => _pending.Count;

    public Task SendAsync(MimeMessage message, CancellationToken cancellationToken)
        => SendAsync(message, EmailContext.Unknown, cancellationToken);

    public async Task SendAsync(MimeMessage message, EmailContext context, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(message);
        ArgumentNullException.ThrowIfNull(context);
        try
        {
            await inner.SendAsync(message, cancellationToken);
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            throw;
        }
        catch (Exception ex)
        {
            Track(RetryAsync(message, context, EmailErrorKind.From(ex)));
        }
    }

    public async Task WhenIdleAsync()
    {
        while (!_pending.IsEmpty)
        {
            await Task.WhenAll(_pending.Keys);
            await Task.Yield();
        }
    }

    public void Dispose()
    {
        if (Interlocked.Exchange(ref _disposed, 1) == 1)
        {
            return;
        }

        _stop.Cancel();
        _stop.Dispose();
    }

    private void Track(Task task)
    {
        _pending[task] = 0;
        _ = task.ContinueWith(t => _pending.TryRemove(t, out _), TaskScheduler.Default);
    }

    // Runs synchronously up to the first Task.Delay, so the first timer exists before SendAsync returns.
    private async Task RetryAsync(MimeMessage message, EmailContext context, string lastKind)
    {
        var stop = _stop.Token;
        short attempts = 1;
        try
        {
            foreach (var delay in Delays)
            {
                await Task.Delay(delay, time, stop);
                attempts++;
                try
                {
                    await inner.SendAsync(message, stop);
                    return;
                }
                catch (OperationCanceledException) when (stop.IsCancellationRequested)
                {
                    throw;
                }
                catch (Exception ex)
                {
                    lastKind = EmailErrorKind.From(ex);
                }
            }

            await RecordFailureAsync(context, attempts, lastKind, stop);
        }
        catch (OperationCanceledException) when (stop.IsCancellationRequested)
        {
        }
        catch (Exception ex)
        {
            LogRecordFailed(logger, ex.GetType().Name);
        }
    }

    private async Task RecordFailureAsync(EmailContext context, short attempts, string kind, CancellationToken stop)
    {
        await using var scope = scopes.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        long? recipient = null;
        if (context.RecipientAccountId is { } id
            && await db.Set<Account>().AnyAsync(a => a.Id == id, stop))
        {
            recipient = id;
        }

        db.Set<EmailFailure>().Add(new EmailFailure
        {
            TemplateId = context.TemplateId,
            RecipientAccountId = recipient,
            Attempts = attempts,
            ErrorKind = kind,
            FailedAt = time.GetUtcNow(),
        });
        await db.SaveChangesAsync(stop);
    }

    [LoggerMessage(Level = LogLevel.Error, Message = "Recording an email failure did not complete: {ErrorType}")]
    private static partial void LogRecordFailed(ILogger logger, string errorType);
}
