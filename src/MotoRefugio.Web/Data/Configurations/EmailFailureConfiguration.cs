using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Data.Configurations;

public class EmailFailureConfiguration : IEntityTypeConfiguration<EmailFailure>
{
    public void Configure(EntityTypeBuilder<EmailFailure> builder)
    {
        builder.HasKey(e => e.Id);
        builder.Property(e => e.TemplateId).IsRequired().HasMaxLength(50);
        builder.Property(e => e.ErrorKind).IsRequired().HasMaxLength(30);
        builder.HasOne<Account>().WithMany().HasForeignKey(e => e.RecipientAccountId).OnDelete(DeleteBehavior.Cascade);
        builder.HasIndex(e => e.FailedAt);
        builder.HasIndex(e => e.RecipientAccountId);
        builder.ToTable(t => t.HasCheckConstraint("ck_email_failure_attempts", "attempts >= 1"));
    }
}
