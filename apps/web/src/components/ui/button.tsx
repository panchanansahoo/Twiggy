import type { ComponentProps } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex min-h-10 items-center justify-center gap-2 rounded-xl px-4 text-sm font-bold tracking-[-0.01em] transition-all duration-200 disabled:pointer-events-none disabled:opacity-55 [&_svg]:size-4",
  {
    variants: {
      variant: {
        default:
          "bg-gradient-to-b from-[#d8440c] to-[#b83607] text-primary-foreground shadow-[0_1px_2px_rgba(68,20,4,0.22),0_6px_16px_rgba(192,56,8,0.22),inset_0_1px_0_rgba(255,255,255,0.2)] hover:from-[#e34b12] hover:to-[#a83106] hover:shadow-[0_2px_4px_rgba(68,20,4,0.24),0_10px_22px_rgba(192,56,8,0.28),inset_0_1px_0_rgba(255,255,255,0.25)] hover:-translate-y-px active:translate-y-0 active:scale-[0.985]",
        outline:
          "border border-[#dfd6ca] bg-[#fffdfb] text-[#1b1612] shadow-[0_1px_2px_rgba(62,28,8,0.05),inset_0_1px_0_rgba(255,255,255,0.9)] hover:border-[#f0bfa1] hover:bg-[#fff6ee] hover:text-[#a83106] active:scale-[0.985]",
        ghost:
          "text-[#2c2520] hover:bg-[#f1eae0] hover:text-[#1b1612] active:scale-[0.985]",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

function Button({
  className,
  variant,
  type = "button",
  ...props
}: ComponentProps<"button"> & VariantProps<typeof buttonVariants>) {
  return (
    <button
      type={type}
      data-slot="button"
      className={cn(buttonVariants({ variant, className }))}
      {...props}
    />
  );
}

export { Button, buttonVariants };
