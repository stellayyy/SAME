args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 2) {
  stop("Usage: Rscript desktop_raster_terra_analysis.R config.json output.json")
}
if (!requireNamespace("jsonlite", quietly = TRUE)) stop("请先安装 R 包 jsonlite")
if (!requireNamespace("terra", quietly = TRUE)) stop("请先安装 R 包 terra")

`%||%` <- function(a, b) if (is.null(a) || length(a) == 0L) b else a
config <- jsonlite::fromJSON(args[[1]])
result_path <- args[[2]]
output_dir <- config$output_dir
window_size <- as.integer(config$window_size %||% 5L)
scatter_max_points <- as.integer(config$scatter_max_points %||% 50000L)
zero_epsilon <- as.numeric(config$zero_epsilon %||% 1e-12)
write_local_rasters <- isTRUE(config$write_local_rasters %||% TRUE)
write_scatter_plot <- isTRUE(config$write_scatter_plot %||% TRUE)
python_scatter_plot <- isTRUE(config$python_scatter_plot %||% FALSE)
selected_metrics <- unique(as.character(unlist(config$selected_metrics %||%
  c("me", "mae", "mse", "rmse", "mre", "pearson", "spearman"), use.names = FALSE)))
local_metric_names <- c("lme", "lmae", "lmse", "lrmse", "lmre", "local_corr", "coefficient_origin", "local_r2_origin")
local_metrics_requested <- intersect(selected_metrics, local_metric_names)
resampling <- config$resampling %||% "bilinear"

raster_paths <- config$raster_paths %||% character()
if (!length(raster_paths)) {
  raster_paths <- c(config$reference_path %||% "", config$comparison_path %||% "")
}
raster_paths <- as.character(raster_paths[nzchar(raster_paths)])
if (length(raster_paths) < 2) stop("栅格分析至少需要两个栅格数据集")
if (any(!file.exists(raster_paths))) stop("栅格输入文件不存在")
if (is.na(window_size) || window_size < 3 || window_size %% 2 != 1) {
  stop("window_size 必须是大于等于 3 的奇数")
}

dir.create(output_dir, showWarnings = FALSE, recursive = TRUE)
dir.create(file.path(output_dir, "temp"), showWarnings = FALSE, recursive = TRUE)
suppressPackageStartupMessages(library(terra))
terraOptions(tempdir = file.path(output_dir, "temp"))

safe_mean <- function(x, ...) {
  x <- x[is.finite(x)]
  if (!length(x)) {
    return(NA_real_)
  }
  mean(x)
}
safe_median <- function(x, ...) {
  x <- x[is.finite(x)]
  if (!length(x)) {
    return(NA_real_)
  }
  median(x)
}
safe_statistics <- function(x) {
  x <- x[is.finite(x)]
  if (!length(x)) {
    return(list(
      count = 0L, min = NA_real_, q1 = NA_real_, median = NA_real_,
      q3 = NA_real_, max = NA_real_, mean = NA_real_, sd = NA_real_
    ))
  }
  quartiles <- quantile(x, probs = c(0.25, 0.5, 0.75), na.rm = TRUE, names = FALSE)
  list(
    count = length(x),
    min = min(x),
    q1 = quartiles[[1]],
    median = quartiles[[2]],
    q3 = quartiles[[3]],
    max = max(x),
    mean = mean(x),
    sd = if (length(x) >= 2) sd(x) else NA_real_
  )
}
safe_rmse <- function(x, ...) {
  x <- x[is.finite(x)]
  if (!length(x)) {
    return(NA_real_)
  }
  sqrt(mean(x^2))
}
safe_rms_from_squared <- function(x, ...) {
  x <- x[is.finite(x)]
  if (!length(x)) {
    return(NA_real_)
  }
  sqrt(mean(x))
}
safe_mre <- function(reference, comparison) {
  ok <- is.finite(reference) & is.finite(comparison) & abs(reference) > zero_epsilon
  if (!any(ok)) {
    return(NA_real_)
  }
  mean(abs((reference[ok] - comparison[ok]) / reference[ok]))
}
json_number <- function(value) {
  if (length(value) == 0 || !is.finite(value)) NA_real_ else value
}
write_result <- function(x, filename) {
  writeRaster(x, file.path(output_dir, filename),
    overwrite = TRUE,
    filetype = "GTiff", gdal = c("COMPRESS=LZW")
  )
}
safe_name <- function(value) {
  value <- gsub("[^A-Za-z0-9_-]+", "_", value)
  value <- gsub("^_+|_+$", "", value)
  if (!nzchar(value)) "raster" else value
}

raster_bands <- as.integer(unlist(config$raster_bands %||% rep(1L, length(raster_paths))))
if (length(raster_bands) != length(raster_paths) || any(is.na(raster_bands) | raster_bands < 1L)) stop("raster_bands 参数无效")
input_names <- config$raster_names %||% tools::file_path_sans_ext(basename(raster_paths))
input_names <- as.character(input_names)
if (length(input_names) != length(raster_paths)) {
  input_names <- tools::file_path_sans_ext(basename(raster_paths))
}
display_names <- input_names
input_names <- make.unique(vapply(input_names, safe_name, character(1)))

rasters <- Map(function(path, band) {
  raster <- terra::rast(path)
  if (band > terra::nlyr(raster)) stop(sprintf("栅格 %s 不含第 %s 波段", basename(path), band))
  raster[[band]]
}, raster_paths, raster_bands)
reference_grid <- rasters[[1]]
aligned <- vector("list", length(rasters))
aligned[[1]] <- reference_grid
if (length(rasters) > 1) {
  for (index in 2:length(rasters)) {
    same_grid <- isTRUE(terra::compareGeom(rasters[[index]], reference_grid, stopOnError = FALSE))
    if (!same_grid && !isTRUE(config$align_rasters %||% TRUE)) {
      stop(sprintf("栅格 %s 网格不一致，请启用自动对齐", display_names[[index]]))
    }
    aligned[[index]] <- if (same_grid) rasters[[index]] else terra::project(rasters[[index]], reference_grid, method = resampling)
  }
}
names(aligned) <- input_names

window <- matrix(1, nrow = window_size, ncol = window_size)
artifact_names <- character()
pairwise_metrics <- list()
local_statistics <- list()
first_pair_metrics <- NULL
first_local_preview <- numeric()

for (left_index in seq_len(length(aligned) - 1L)) {
  for (right_index in (left_index + 1L):length(aligned)) {
    left <- aligned[[left_index]]
    right <- aligned[[right_index]]
    names(left) <- "left"
    names(right) <- "right"
    valid_mask <- ifel(is.finite(left) & is.finite(right), 1, NA)
    left_valid <- mask(left, valid_mask)
    right_valid <- mask(right, valid_mask)
    left_values <- values(left_valid, mat = FALSE)
    right_values <- values(right_valid, mat = FALSE)
    ok <- is.finite(left_values) & is.finite(right_values)
    if (!any(ok)) next
    left_values <- left_values[ok]
    right_values <- right_values[ok]
    difference_values <- left_values - right_values
    has_variation <- length(left_values) >= 2 && stats::sd(left_values) > 0 && stats::sd(right_values) > 0
    pearson <- if (has_variation) cor(left_values, right_values) else NA_real_
    spearman <- if (has_variation) cor(left_values, right_values, method = "spearman") else NA_real_
    regression <- if (length(right_values) >= 2 && stats::sd(right_values) > 0) {
      stats::lm(left_values ~ right_values)
    } else {
      NULL
    }
    regression_coefficients <- if (is.null(regression)) c(NA_real_, NA_real_) else stats::coef(regression)
    mse <- safe_mean(difference_values^2)
    pair_key <- paste(input_names[left_index], input_names[right_index], sep = "__vs__")
    available_metrics <- list(
      me = json_number(safe_mean(difference_values)),
      mae = json_number(safe_mean(abs(difference_values))),
      mse = json_number(mse),
      rmse = json_number(sqrt(mse)),
      mre = json_number(safe_mre(left_values, right_values)),
      r2 = json_number(if (is.null(regression)) NA_real_ else summary(regression)$r.squared),
      slope = json_number(regression_coefficients[[2]]),
      intercept = json_number(regression_coefficients[[1]]),
      pearson = json_number(pearson),
      spearman = json_number(spearman),
      samples = length(left_values),
      valid_cells = length(left_values)
    )
    pair_metrics <- c(
      list(left = input_names[left_index], right = input_names[right_index]),
      available_metrics[intersect(selected_metrics, names(available_metrics))],
      list(valid_cells = length(left_values), samples = length(left_values))
    )
    pairwise_metrics[[pair_key]] <- pair_metrics
    if (is.null(first_pair_metrics)) first_pair_metrics <- pair_metrics

    if (length(local_metrics_requested)) {
      prefix <- paste0(safe_name(input_names[left_index]), "__vs__", safe_name(input_names[right_index]))
      difference <- left_valid - right_valid
      local_me <- focal(difference, w = window, fun = safe_mean, na.rm = FALSE, fill = NA)
      local_mse <- focal(difference^2, w = window, fun = safe_mean, na.rm = FALSE, fill = NA)
      local_layers <- list(lme = local_me, lmae = focal(abs(difference), w = window, fun = safe_mean, na.rm = FALSE, fill = NA),
                           lmse = local_mse, lrmse = sqrt(local_mse))
      if ("lmre" %in% local_metrics_requested) {
        relative <- ifel(abs(left_valid) > zero_epsilon, abs(difference) / abs(left_valid), NA)
        local_layers$lmre <- focal(relative, w = window, fun = safe_mean, na.rm = FALSE, fill = NA)
      }
      if (any(c("local_corr", "coefficient_origin", "local_r2_origin") %in% local_metrics_requested)) {
        local_sum <- function(raster) focal(raster, w = window, fun = sum, na.rm = TRUE, fill = NA)
        local_count <- local_sum(ifel(is.finite(difference), 1, NA))
        sum_x <- local_sum(right_valid)
        sum_y <- local_sum(left_valid)
        sum_xy <- local_sum(left_valid * right_valid)
        sum_xx <- local_sum(right_valid^2)
        sum_yy <- local_sum(left_valid^2)
        if ("coefficient_origin" %in% local_metrics_requested) local_layers$coefficient_origin <- sum_xy / sum_xx
        if ("local_r2_origin" %in% local_metrics_requested) local_layers$local_r2_origin <- (sum_xy^2) / (sum_xx * sum_yy)
        if ("local_corr" %in% local_metrics_requested) {
          covariance <- sum_xy - sum_x * sum_y / local_count
          variance_x <- sum_xx - sum_x^2 / local_count
          variance_y <- sum_yy - sum_y^2 / local_count
          local_layers$local_corr <- (covariance / sqrt(variance_x * variance_y))
        }
      }
      local_statistics[[pair_key]] <- lapply(local_layers[local_metrics_requested], function(layer) {
        safe_statistics(values(layer, mat = FALSE))
      })
      names(local_statistics[[pair_key]]) <- local_metrics_requested
      for (metric in local_metrics_requested) {
        output_name <- switch(metric, lme = "local_ME", lmae = "local_MAE", lmse = "local_MSE", lrmse = "local_RMSE",
                              lmre = "local_MRE", local_corr = "local_Correlation", coefficient_origin = "local_Origin_Coefficient",
                              local_r2_origin = "local_Origin_R2")
        if (write_local_rasters) {
          filename <- paste0(prefix, "__", output_name, ".tif")
          write_result(local_layers[[metric]], filename)
          artifact_names <- c(artifact_names, filename)
        }
        first_pair_metrics[[paste0(metric, "_median")]] <- local_statistics[[pair_key]][[metric]]$median
      }
      if (!length(first_local_preview)) {
        preview_metric <- if ("lmae" %in% local_metrics_requested) "lmae" else local_metrics_requested[[1]]
        preview_values <- values(local_layers[[preview_metric]], mat = FALSE)
        first_local_preview <- head(preview_values[is.finite(preview_values)], 1000)
      }
    }
    if (isTRUE(config$write_difference %||% FALSE)) {
      filename <- paste0(safe_name(input_names[left_index]), "__vs__", safe_name(input_names[right_index]), "__difference.tif")
      write_result(left_valid - right_valid, filename)
      artifact_names <- c(artifact_names, filename)
    }
  }
}
if (!length(pairwise_metrics)) stop("栅格之间没有重叠的有效像元")

if (write_scatter_plot) {
  matrix_values <- lapply(aligned, function(raster) values(raster, mat = FALSE))
  scatter_data <- as.data.frame(matrix_values, check.names = FALSE)
  names(scatter_data) <- input_names
  scatter_data <- scatter_data[complete.cases(scatter_data), , drop = FALSE]
  if (nrow(scatter_data) >= 3) {
    set.seed(20260917)
    draw_data <- scatter_data
    if (nrow(draw_data) > scatter_max_points) {
      draw_data <- draw_data[sample.int(nrow(draw_data), scatter_max_points), , drop = FALSE]
    }
    write.csv(draw_data, file.path(output_dir, "raster_scatter_data.csv"), row.names = FALSE)
    if (!python_scatter_plot) {
      panel_scatter <- function(x, y, ...) {
        points(x, y, pch = 16, col = grDevices::adjustcolor("#2C6E9E", alpha.f = 0.18), cex = 0.45)
        finite <- is.finite(x) & is.finite(y)
        if (!any(finite)) {
          return()
        }
        abline(a = 0, b = 1, col = "#777777", lty = 2, lwd = 1)
        if (sum(finite) >= 2 && sum(x[finite]^2) > 0) {
          fit <- lm(y[finite] ~ x[finite] - 1)
          abline(fit, col = "#C43D3D", lwd = 1.2)
        }
      }
      panel_hist <- function(x, ...) {
        x <- x[is.finite(x)]
        if (!length(x)) {
          return()
        }
        histogram <- hist(x, plot = FALSE, breaks = 20)
        rect(histogram$breaks[-length(histogram$breaks)], 0,
          histogram$breaks[-1], histogram$counts,
          col = "#B9D8D1", border = "white"
        )
      }
      matrix_png <- file.path(output_dir, "raster_scatter_matrix.png")
      grDevices::png(matrix_png,
        width = max(1200, 420 * length(input_names)),
        height = max(1200, 420 * length(input_names)), res = 150
      )
      pairs(draw_data,
        lower.panel = panel_scatter, upper.panel = panel_scatter,
        diag.panel = panel_hist, labels = input_names,
        main = "Raster pixel scatterplot matrix"
      )
      grDevices::dev.off()
      matrix_pdf <- file.path(output_dir, "raster_scatter_matrix.pdf")
      grDevices::pdf(matrix_pdf,
        width = max(7, 2.8 * length(input_names)),
        height = max(7, 2.8 * length(input_names))
      )
      pairs(draw_data,
        lower.panel = panel_scatter, upper.panel = panel_scatter,
        diag.panel = panel_hist, labels = input_names,
        main = "Raster pixel scatterplot matrix"
      )
      grDevices::dev.off()
      artifact_names <- c(artifact_names, "raster_scatter_matrix.png", "raster_scatter_matrix.pdf")
    }
  }
}

artifacts <- as.list(file.path(output_dir, artifact_names))
names(artifacts) <- tools::file_path_sans_ext(artifact_names)
result <- list(
  status = "success",
  engine = "R / terra",
  message = paste0(
    "栅格多数据集分析完成：", length(raster_paths), " 个栅格，",
    length(pairwise_metrics), " 组两两比较"
  ),
  raster_names = display_names,
  raster_display_names = display_names,
  pairwise_metrics = pairwise_metrics,
  local_statistics = local_statistics,
  metrics = first_pair_metrics,
  output_dir = output_dir,
  artifacts = artifacts,
  local_values = first_local_preview
)
jsonlite::write_json(result, result_path, auto_unbox = TRUE, pretty = TRUE, na = "null")
jsonlite::write_json(result, file.path(output_dir, "result.json"), auto_unbox = TRUE, pretty = TRUE, na = "null")
