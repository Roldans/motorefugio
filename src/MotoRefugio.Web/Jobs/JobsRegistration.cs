using MotoRefugio.Web.Jobs.Rules;

namespace MotoRefugio.Web.Jobs;

public static class JobsRegistration
{
    public static IServiceCollection AddJobs(this IServiceCollection services)
    {
        services.AddScoped<JobLeaseService>();
        services.AddScoped<RetentionJob>();
        services.AddScoped<IRetentionJob>(sp => sp.GetRequiredService<RetentionJob>());
        services.AddScoped<IRetentionRule, Rule07LogRetention>();
        services.AddScoped<IRetentionRule, Rule08SignInLinks>();
        services.AddScoped<IRetentionRule, Rule09Sessions>();
        services.AddHostedService<RetentionHostedService>();
        return services;
    }
}
