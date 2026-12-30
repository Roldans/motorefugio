using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Data.Configurations;

public class SignInLinkConfiguration : IEntityTypeConfiguration<SignInLink>
{
    public void Configure(EntityTypeBuilder<SignInLink> builder)
    {
        builder.HasKey(l => l.Id);
        builder.Property(l => l.Kind).IsRequired();
        builder.Property(l => l.TokenHash).IsRequired();
        builder.Property(l => l.PendingEmail).HasMaxLength(254);
        builder.Property(l => l.TargetPath).HasMaxLength(200).IsRequired();
        builder.HasOne<Account>().WithMany().HasForeignKey(l => l.AccountId).OnDelete(DeleteBehavior.Cascade);
        builder.HasIndex(l => l.TokenHash).IsUnique();
        builder.HasIndex(l => l.ExpiresAt);
        builder.HasIndex(l => l.UsedAt);
        builder.ToTable(t =>
        {
            t.HasCheckConstraint("ck_sign_in_link_kind", "kind IN ('magic', 'email_link')");
            t.HasCheckConstraint("ck_sign_in_link_token_hash_length", "octet_length(token_hash) = 32");
            t.HasCheckConstraint(
                "ck_sign_in_link_account_or_pending",
                "(account_id IS NOT NULL AND pending_email IS NULL) "
                + "OR (kind = 'magic' AND account_id IS NULL AND pending_email IS NOT NULL)");
        });
    }
}
