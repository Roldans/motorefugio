using System;
using Microsoft.EntityFrameworkCore.Migrations;
using Npgsql.EntityFrameworkCore.PostgreSQL.Metadata;

#nullable disable

namespace MotoRefugio.Web.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddSignInLink : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "sign_in_link",
                columns: table => new
                {
                    id = table.Column<long>(type: "bigint", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityByDefaultColumn),
                    kind = table.Column<string>(type: "text", nullable: false),
                    token_hash = table.Column<byte[]>(type: "bytea", nullable: false),
                    account_id = table.Column<long>(type: "bigint", nullable: true),
                    pending_email = table.Column<string>(type: "character varying(254)", maxLength: 254, nullable: true),
                    target_path = table.Column<string>(type: "character varying(200)", maxLength: 200, nullable: false),
                    expires_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    used_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_sign_in_link", x => x.id);
                    table.CheckConstraint("ck_sign_in_link_account_or_pending", "(account_id IS NOT NULL AND pending_email IS NULL) OR (kind = 'magic' AND account_id IS NULL AND pending_email IS NOT NULL)");
                    table.CheckConstraint("ck_sign_in_link_kind", "kind IN ('magic', 'email_link')");
                    table.CheckConstraint("ck_sign_in_link_token_hash_length", "octet_length(token_hash) = 32");
                    table.ForeignKey(
                        name: "fk_sign_in_link_account_account_id",
                        column: x => x.account_id,
                        principalTable: "account",
                        principalColumn: "id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateIndex(
                name: "ix_sign_in_link_account_id",
                table: "sign_in_link",
                column: "account_id");

            migrationBuilder.CreateIndex(
                name: "ix_sign_in_link_expires_at",
                table: "sign_in_link",
                column: "expires_at");

            migrationBuilder.CreateIndex(
                name: "ix_sign_in_link_token_hash",
                table: "sign_in_link",
                column: "token_hash",
                unique: true);

            migrationBuilder.CreateIndex(
                name: "ix_sign_in_link_used_at",
                table: "sign_in_link",
                column: "used_at");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "sign_in_link");
        }
    }
}
