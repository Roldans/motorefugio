using Microsoft.EntityFrameworkCore;

namespace MotoRefugio.Web.Data;

public static class DatabaseMigrator
{
    public static void Migrate(string connectionString)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(connectionString);

        var options = new DbContextOptionsBuilder<AppDbContext>().UseNpgsql(connectionString).Options;
        using var context = new AppDbContext(options);
        context.Database.Migrate();
    }
}
