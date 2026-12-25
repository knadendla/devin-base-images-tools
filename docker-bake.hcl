variable "TAG" {
  default = "noble-2026-12-25"
}

variable "IMAGE_PREFIX" {
  default = "ghcr.io/knadendla/devin-base-images-tools"
}

group "default" {
  targets = ["java", "node", "go", "testing"]
}

target "common" {
  context    = "."
  dockerfile = "Dockerfile"
  platforms  = ["linux/amd64"]
}

target "java" {
  inherits = ["common"]
  target   = "java"
  tags     = ["${IMAGE_PREFIX}/java:${TAG}"]
}

target "node" {
  inherits = ["common"]
  target   = "node"
  tags     = ["${IMAGE_PREFIX}/node:${TAG}"]
}

target "go" {
  inherits = ["common"]
  target   = "go"
  tags     = ["${IMAGE_PREFIX}/go:${TAG}"]
}

target "testing" {
  inherits = ["common"]
  target   = "testing"
  tags     = ["${IMAGE_PREFIX}/testing:playwright-1.65.2-noble"]
  shm-size = "1g"
}
