using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Data.Configurations;

public class AbuseLogEntryConfiguration : IEntityTypeConfiguration<AbuseLogEntry>
{
    public void Configure(EntityTypeBuilder<AbuseLogEntry> builder)
    {
        builder.HasKey(e => e.Id);
        builder.Property(e => e.Kind).IsRequired();
        builder.Property(e => e.KeyHash).IsRequired();
        builder.HasIndex(e => e.CreatedAt);
        builder.ToTable(t =>
        {
            t.HasCheckConstraint(
                "ck_abuse_log_entry_kind",
                "kind IN ('signin_request', 'report', 'request_sent', 'relay_rejected', 'relay_ended_reply')");
            t.HasCheckConstraint("ck_abuse_log_entry_key_hash_length", "octet_length(key_hash) = 32");
        });
    }
}
