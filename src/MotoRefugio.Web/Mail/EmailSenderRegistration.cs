using Microsoft.Extensions.Options;
using MotoRefugio.Web.Configuration;

namespace MotoRefugio.Web.Mail;

public static class EmailSenderRegistration
{
    /// <summary>
    /// Registers <see cref="IEmailSender"/> (a retrying wrapper) for the sink named by Email:Sink (File when unset). A bad value is
    /// refused by the startup validator; resolving the sender with one throws.
    /// </summary>
    public static IServiceCollection AddEmailSender(this IServiceCollection services)
    {
        services.AddSingleton<InMemoryEmailSender>(sp => new InMemoryEmailSender(sp.GetRequiredService<TimeProvider>()));
        services.AddSingleton<RetryingEmailSender>(sp => new RetryingEmailSender(
            Create(sp),
            sp.GetRequiredService<IServiceScopeFactory>(),
            sp.GetRequiredService<TimeProvider>(),
            sp.GetRequiredService<ILogger<RetryingEmailSender>>()));
        services.AddSingleton<IEmailSender>(sp => sp.GetRequiredService<RetryingEmailSender>());
        return services;
    }

    private static IEmailSender Create(IServiceProvider sp)
    {
        var options = sp.GetRequiredService<IOptions<EmailOptions>>().Value;
        var time = sp.GetRequiredService<TimeProvider>();
        var sink = string.IsNullOrWhiteSpace(options.Sink) ? EmailSink.File : ParseOrThrow(options.Sink);
        return sink switch
        {
            EmailSink.File => new FileEmailSender(ResolveOutbox(sp, options), time),
            EmailSink.Console => new ConsoleEmailSender(time),
            _ => sp.GetRequiredService<InMemoryEmailSender>(),
        };
    }

    private static EmailSink ParseOrThrow(string raw)
        => AppSettingsValidator.TryParseSink(raw, out var sink)
            ? sink
            : throw new InvalidOperationException("Email:Sink must be one of File, Console or InMemory.");

    private static string ResolveOutbox(IServiceProvider sp, EmailOptions options)
        => Path.GetFullPath(options.OutboxDirectory, sp.GetRequiredService<IHostEnvironment>().ContentRootPath);
}
