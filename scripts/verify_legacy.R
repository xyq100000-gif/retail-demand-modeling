# Base R. Refit six model specifications on forward splits and compare an extra mean baseline.
args <- commandArgs(trailingOnly=TRUE)
if (length(args) != 2) stop("Supply grocery.csv and stage2_model_summary.csv")
g <- read.csv(args[1], stringsAsFactors=FALSE)
reference <- read.csv(args[2], stringsAsFactors=FALSE)
w <- sort(unique(g$WEEK_END_DATE))
g$t <- match(g$WEEK_END_DATE, w)
stopifnot(nrow(g) == 9996, length(w) == 156, all(complete.cases(g)))
cat("Rows, weeks, stores, products, zero-unit records\n")
print(c(nrow(g), length(w), length(unique(g$STORE_NUM)), length(unique(g$UPC)), sum(g$UNITS == 0)))
g$sku <- factor(g$UPC)
g$store <- factor(g$STORE_NUM)
g$manufacturer <- factor(g$MANUFACTURER)
g$lp <- log(g$BASE_PRICE)
g$disc <- 1 - g$PRICE/g$BASE_PRICE
g$s1 <- sin(2*pi*g$t/52)
g$c1 <- cos(2*pi*g$t/52)
g$s2 <- sin(4*pi*g$t/52)
g$c2 <- cos(4*pi*g$t/52)
mods <- list(
  M0 = log1p(UNITS) ~ lp + disc + DISPLAY + FEATURE + TPR_ONLY + manufacturer + t,
  M1 = UNITS ~ lp + disc + DISPLAY + FEATURE + TPR_ONLY + manufacturer + t,
  M2 = UNITS ~ lp + disc + DISPLAY + FEATURE + TPR_ONLY + manufacturer + t + s1 + c1 + s2 + c2,
  M3 = UNITS ~ lp + disc + DISPLAY + FEATURE + TPR_ONLY + sku + t + s1 + c1 + s2 + c2,
  M4 = UNITS ~ lp + disc + DISPLAY + FEATURE + TPR_ONLY + sku + store + t + s1 + c1 + s2 + c2,
  M5 = UNITS ~ lp + disc + DISPLAY + FEATURE + TPR_ONLY + sku + store + t + s1 + c1 + s2 + c2 + lp:DISPLAY + disc:DISPLAY
)
endpts <- c(seq(72, 120, 12), 132)
out <- list()
for (j in seq_along(endpts)) {
  hi <- endpts[j]
  tr <- g[g$t <= hi, ]
  te <- g[g$t > hi & g$t <= hi + ifelse(j == 6, 24, 12), ]
  for (k in c(names(mods), "past_mean")) {
    if (k == "past_mean") {
      # New audit comparator. Use product-level mean for previously unseen store-product pairs.
      hist <- tapply(tr$UNITS, paste(tr$STORE_NUM, tr$UPC), mean)
      prod_mean <- tapply(tr$UNITS, as.character(tr$UPC), mean)
      pred <- as.numeric(hist[paste(te$STORE_NUM, te$UPC)])
      miss <- is.na(pred)
      pred[miss] <- prod_mean[as.character(te$UPC[miss])]
      cat("Window", j, "fallback count", sum(miss), "\n")
    } else {
      fit <- if (k == "M0") lm(mods[[k]], data=tr) else glm(mods[[k]], data=tr, family=poisson())
      pred <- as.numeric(predict(fit, newdata=te, type="response"))
      if (k == "M0") pred <- pmax(expm1(pred), 0)
    }
    stopifnot(all(is.finite(pred)))
    err <- te$UNITS - pred
    out[[length(out) + 1]] <- data.frame(fold=j, model=k, n_train=nrow(tr), n_test=nrow(te),
                                         rmse=sqrt(mean(err^2)), mae=mean(abs(err)))
  }
}
res <- do.call(rbind, out)
stopifnot(nrow(reference) == 6)
for (i in seq_len(nrow(reference))) {
  s <- res[res$model == substr(reference$model[i],1,2), ]
  stopifnot(nrow(s) == 6)
  for (m in c("rmse","mae")) {
    stopifnot(abs(mean(s[[m]][1:5]) - reference[[paste0("rolling_mean_",m)]][i]) < 1e-5)
    stopifnot(abs(s[[m]][6] - reference[[paste0("holdout_",m)]][i]) < 1e-5)
  }
}
cat("Rolling averages\n")
print(aggregate(cbind(rmse,mae) ~ model, data=res[res$fold < 6, ], FUN=mean))
cat("Final holdout\n")
print(res[res$fold == 6, ])
cat("Window-level comparison\n")
print(res[res$model %in% c("M3","M4","M5","past_mean"), ])

